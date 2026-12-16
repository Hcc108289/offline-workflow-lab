"""Pure, offline evidence gates; records are assertions, not proof of execution."""
import csv
import io
import json
import re
from decimal import Decimal

METERS = ("calls", "context_tokens", "output_tokens", "tool_calls")
SPLITS = ("dev", "holdout", "final")
SCENES = ("csv", "jsonl")


def require(value, message="invalid experiment contract"):
    if not value:
        raise ValueError(message)


def digest(s):
    return isinstance(s, str) and bool(re.fullmatch("[0-9a-f]{64}", s))


def unique(rows):
    out = {}
    for row in rows:
        k = row["id"]
        require(isinstance(k, str) and k and k not in out)
        out[k] = row
    return out


def object_pairs(pairs):
    d = dict(pairs)
    require(len(d) == len(pairs), "duplicate JSON member")
    return d


def reject(_):
    raise ValueError("nonfinite JSON number")


def typed(x):
    if isinstance(x, dict):
        return ("object", tuple((k, typed(v)) for k, v in sorted(x.items())))
    if isinstance(x, list):
        return ("array", tuple(map(typed, x)))
    return (type(x).__name__, x)


def parse(scene, raw):
    require(isinstance(raw, str) and len(raw) <= 1_000_000 and "\0" not in raw)
    raw = raw.removeprefix("\ufeff")
    if scene == "csv":
        rows = list(csv.reader(io.StringIO(raw, newline=""), strict=True))
        require(rows and rows[0] and all(rows[0]) and len(rows[0]) == len(set(rows[0]))
                and all(len(r) == len(rows[0]) for r in rows))
        return rows
    lines = raw.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    require(lines)
    values = [json.loads(line, object_pairs_hook=object_pairs, parse_int=Decimal,
                         parse_float=Decimal, parse_constant=reject) for line in lines]
    require(all(isinstance(v, dict) for v in values))
    return list(map(typed, values))


def decide(plan, observations):
    """Return stage evidence and recommended effective artifact; never update files."""
    arms, tasks = unique(plan["arms"]), unique(plan["tasks"])
    base, strong = plan["baseline"], plan["strong"]
    caps, scoring = plan["caps"], plan["scoring_sha256"]
    model, config = plan["model"], plan["config"]
    limit, gain = plan["max_evaluations"], plan["min_gain"]
    require(isinstance(model, str) and model.strip() and digest(config) and digest(scoring))
    require(base in arms and isinstance(strong, list) and len(strong) == len(set(strong))
            and all(a in arms and a != base for a in strong))
    require(all(digest(a["sha256"]) for a in arms.values()))
    require(set(caps) == set(METERS) and all(type(v) is int and v >= 0 for v in caps.values()) and caps["calls"] > 0)
    require(type(limit) is int and limit > 0 and type(gain) is int and gain > 0)
    require(all(t["scene"] in SCENES and t["split"] in SPLITS and digest(t["input_sha256"]) for t in tasks.values()))
    require({(t["scene"], t["split"]) for t in tasks.values()} == {(c,s) for c in SCENES for s in SPLITS})
    factors = plan.get("ablations", [])
    require(all(isinstance(p, list) and len(p) == 2 and p[0] in arms and p[1] in arms and p[0] != p[1] for p in factors))
    require(isinstance(observations, list) and len(observations) <= limit)
    rows = {}
    total = dict.fromkeys(METERS, 0)
    for r in observations:
        t, a = r["task"], r["arm"]
        require(t in tasks and a in arms and (t,a) not in rows)
        require((r["model"], r["config"], r["artifact_sha256"], r["input_sha256"], r["scoring_sha256"])
                == (model, config, arms[a]["sha256"], tasks[t]["input_sha256"], scoring))
        u = r["usage"]
        require(set(u) == set(METERS) and all(type(n) is int and n >= 0 for n in u.values()) and u["calls"] > 0)
        require(r.get("output") is None or isinstance(r["output"], str))
        for m in METERS:
            total[m] += u[m]
        rows[t,a] = r

    out = {"status":"NOT_RUN", "selected":base, "proposed":None, "stages":{},
           "evaluations":len(rows), "meter_totals":total, "ablation":[], "beats_all_strong":None}
    if not rows:
        return out
    by_split = {s:[t for t, d in tasks.items() if d["split"] == s] for s in SPLITS}

    def compare(keys, a, b, marks):
        gained = sorted(t for t in keys if marks[t,a] and not marks[t,b])
        lost = sorted(t for t in keys if marks[t,b] and not marks[t,a])
        return {"recovered":gained, "new_failures":lost, "net_gain":len(gained)-len(lost),
                "by_scene":{s:sum(tasks[t]["scene"]==s for t in gained)-sum(tasks[t]["scene"]==s for t in lost) for s in SCENES}}

    def score(split, compared):
        keys = by_split[split]
        required = {(t,a) for t in keys for a in compared}
        missing = required - rows.keys()
        if missing:
            out.update(status="BLOCKED", missing={"split":split,"count":len(missing)})
            return None
        marks = {}
        for t in keys:
            d = tasks[t]
            expect = parse(d["scene"], d["expected"])
            for a in compared:
                r = rows[t,a]
                try:
                    valid = parse(d["scene"], r.get("output")) == expect
                except (ValueError, csv.Error, RecursionError, ArithmeticError):
                    valid = False
                marks[t,a] = valid and all(r["usage"][m] <= caps[m] for m in METERS)
        return marks

    def eligible(r):
        return not r["new_failures"] and r["net_gain"] >= gain and min(r["by_scene"].values()) >= 0

    marks = score("dev", arms)
    if marks is None:
        return out
    keys = by_split["dev"]
    dev = {a:compare(keys,a,base,marks) for a in arms if a != base}
    out["stages"]["dev"] = dev
    for a, control in factors:
        out["ablation"].append({"arm":a,"control":control,**compare(keys,a,control,marks)})
    options = [a for a in dev if a not in strong and eligible(dev[a])]
    if not options:
        out["status"] = "NO_WINNER"
        return out
    best = max(dev[a]["net_gain"] for a in options)
    winners = [a for a in options if dev[a]["net_gain"] == best]
    if len(winners) != 1:
        out["status"] = "NO_WINNER"
        return out
    winner = winners[0]
    out["proposed"] = winner
    comparative = []
    for split in ("holdout", "final"):
        marks = score(split, (base,winner,*strong))
        if marks is None:
            return out
        keys = by_split[split]
        trial = compare(keys,winner,base,marks)
        refs = {a:compare(keys,winner,a,marks) for a in strong}
        comparative += [eligible(r) for r in refs.values()]
        out["stages"][split] = {"baseline":trial, "strong":refs}
        if not eligible(trial):
            out["status"] = "ROLLBACK"
            return out
    beats = all(comparative) if strong else None
    out.update(status="ADOPT" if beats is True else "INSUFFICIENT",
               selected=winner if beats is True else base,
               beats_all_strong=beats)
    return out
