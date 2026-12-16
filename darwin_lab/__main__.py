"""Local candidate generation, evidence import, selection proposal and restore."""
from __future__ import annotations
import argparse
import json
import re
import sqlite3
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from . import __version__
from .csv_workflow import (InputError, CSV_MAX, META_MAX, canon, candidates, digest,
                           experiment, marker, need, options, put, raw)

PLAN_MAX = 4 * 1024 * 1024
ARTIFACT_MAX = 4 * 1024 * 1024
OBS_MAX = 24 * 1024 * 1024
TASK_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
FROZEN = {"plan.json":PLAN_MAX,"scoring.bin":ARTIFACT_MAX}
PROTOCOL = ("dev-csv-map.json","dev-jsonl-map.json","dev-policy.json")


def bind(data):
    return {name: digest(value) for name,value in data.items()}


def export(dest, data, schema):
    seal=canon({"schema":schema,"files":bind(data)})
    dest.mkdir(mode=0o700)
    for name,value in data.items():
        put(dest/name,value)
    put(dest/"manifest.json",seal)
    marker(dest/"SEALED.sha256",seal)
    return digest(seal)


def unpack(dest, names, schema):
    seal=raw(dest/"manifest.json",META_MAX)
    need(raw(dest/"SEALED.sha256",65)==(digest(seal)+"\n").encode("ascii"),"seal mismatch")
    contents={name:raw(dest/name,limit) for name,limit in names.items()}
    need(canon({"schema":schema,"files":bind(contents)})==seal,"sealed content changed")
    return contents,digest(seal)


def arms(plan):
    need(isinstance(plan,dict) and isinstance(plan.get("arms"),list),"invalid plan")
    known={}
    for arm in plan["arms"]:
        need(isinstance(arm,dict) and type(arm.get("id")) is str
             and type(arm.get("sha256")) is str and arm["id"] not in known,"invalid arm")
        known[arm["id"]]=arm["sha256"]
    base=plan.get("baseline")
    need(type(base) is str and base in known,"invalid baseline")
    return known


def layout(plan):
    known=arms(plan)
    tasks=plan["tasks"]
    need(isinstance(tasks,list) and 1<=len(tasks)<=96 and 1<=len(known)<=16,
         "too many tasks or arms")
    tid=[t["id"] for t in tasks]
    for ids in (list(known),tid):
        need(all(type(i) is str and TASK_ID.fullmatch(i) for i in ids)
             and len({i.lower() for i in ids})==len(ids),"invalid local ID")
        need(all(not re.fullmatch(r"CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9]",i,re.I) for i in ids),
             "reserved local ID")
    return known,{t["id"]:t for t in tasks}


def task_path(task):
    return "input-"+task+".bin"


def arm_path(arm):
    return "arm-"+arm+".bin"


def frozen(path):
    plan=options(raw(path/"plan.json",PLAN_MAX))
    known,tasks=layout(plan)
    present={x for x in PROTOCOL if (path/x).exists()}
    need(not present or present==set(PROTOCOL),"incomplete development configuration")
    frozen_config={x:META_MAX for x in PROTOCOL} if present else {}
    rules={**FROZEN, **frozen_config, **{task_path(t):CSV_MAX for t in tasks},
           **{arm_path(i):ARTIFACT_MAX for i in known}}
    data,seal=unpack(path,rules,"darwin.lab-frozen.v1")
    need(options(data["plan.json"])==plan,"plan changed while reading")
    return data,seal,plan,known


def reserve(path,seal,plan,task,arm):
    known,tasks=layout(plan)
    need(task in tasks and arm in known,"unknown task or arm")
    with sqlite3.connect(path/"usage.sqlite",timeout=5) as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS ledger (experiment TEXT, task TEXT, arm TEXT, UNIQUE (experiment,task,arm))")
        used=db.execute("SELECT COUNT(*) FROM ledger WHERE experiment=?", (seal,)).fetchone()[0]
        need(used<plan["max_evaluations"],"attempt budget exhausted")
        db.execute("INSERT INTO ledger VALUES (?,?,?)",(seal,task,arm))
    return {"status":"RESERVED","used":used+1,"cap":plan["max_evaluations"],"frozen_sha256":seal}


def decision(plan, observations):
    from .optimizer import decide
    result=decide(plan,observations)
    need(isinstance(result,dict) and result.get("status") in {
        "NOT_RUN","BLOCKED","NO_WINNER","ROLLBACK","ADOPT","INSUFFICIENT"},"invalid decision")
    return result


def evaluated(frozen_sha,plan,observation_bytes):
    observations=options(observation_bytes)
    report=decision(plan, observations)
    return canonical_report(frozen_sha,report,observation_bytes),report


def canonical_report(frozen_sha, report, observation_bytes):
    return canon({"schema":"darwin.lab-assessment-report.v1", "frozen_sha256":frozen_sha,
                  "observations_sha256":digest(observation_bytes),
                  "provenance":"NO_OBSERVATIONS" if report["status"]=="NOT_RUN" else "SUBMITTER_SUPPLIED",
                  "decision":report})


def task_run(task, source, mapping, policy, dest):
    if task["scene"]=="csv":
        return experiment(source,mapping,policy,dest)
    from .notices import experiment_jsonl
    return experiment_jsonl(source,mapping,policy,dest)


def strategy_count(raw_policy):
    from .csv_workflow import STRATEGIES
    p=options(raw_policy)
    need(isinstance(p,dict) and set(p)=={"schema","max_candidates","strategies"}
         and p["schema"]=="darwin.csv-experiment.v1","invalid strategy policy")
    limit,choices=p["max_candidates"],p["strategies"]
    need(type(limit) is int and 1<=limit<=8 and isinstance(choices,list) and 1<=len(choices)<=limit
         and all(isinstance(x,str) and x in STRATEGIES for x in choices)
         and len(set(choices))==len(choices),"invalid candidate budget")
    return choices


def verify_protocol(data,maps,policy,*,required=False):
    if not all(x in data for x in PROTOCOL):
        need(not required,"protected qualification requires preregistered maps and policy")
        return False
    given=(maps["csv"],maps["jsonl"],policy)
    need(all(v==data[k] for k,v in zip(PROTOCOL,given)),"configuration differs from preregistered bytes")
    return True


def suite(plan, data, sha, maps, policy, destination, *, split="dev"):
    from .optimizer import parse
    registered=verify_protocol(data,maps,policy,required=split!="dev")
    choices=strategy_count(policy)
    cases=[t for t in plan["tasks"] if t["split"]==split]
    count=len(cases)*len(choices)
    need(count <= plan["max_evaluations"],"development candidate budget exhausted")
    expected={t["id"]:parse(t["scene"],t["expected"]) for t in cases}
    destination.mkdir(mode=0o700)
    for scene,p in maps.items():
        put(destination/(scene+"-map.json"),p)
    put(destination/"policy.json",policy)
    assessments=[]
    for task in cases:
        tid,scene=task["id"],task["scene"]
        dest=destination/("case-"+tid)
        try:
            exp=task_run(task,data[task_path(tid)],maps[scene],policy,dest)
        except (ValueError,TypeError,RecursionError,ArithmeticError):
            assessments.extend({"task":tid,"scene":scene,"strategy":s,"status":"REJECTED"} for s in choices)
            continue
        for row in exp["results"]:
            strategy=row["strategy"]
            status=row["status"]
            if status=="REPLAY_MATCH":
                candidate=raw(dest/strategy/("output."+scene),8*CSV_MAX)
                try:
                    result=parse(scene,candidate.decode("utf-8"))==expected[tid]
                except (ValueError,TypeError,RecursionError,ArithmeticError):
                    result=False
                status="MATCH" if result else "MISMATCH"
            assessments.append({"task":tid,"scene":scene,"strategy":strategy,"status":status})
    record={"schema":"darwin.lab-development-suite.v1","frozen_sha256":sha,
             "provenance":"DETERMINISTIC_ONLY","planned":count,"selected":None,"cases":assessments,
            "split":split,"registered_configuration":registered,"maps_sha256":bind(maps),"policy_sha256":digest(policy)}
    summary=canon(record)
    put(destination/"suite.json",summary)
    marker(destination/"SEALED.sha256",summary)
    return record


def compare_stage(plan, rows, split):
    candidate="as-declared"
    controls=("identity","source-order")
    tasks={t["id"]:t["scene"] for t in plan["tasks"] if t["split"]==split}
    scores={}
    valid={"MATCH","MISMATCH","REJECTED"}
    for r in rows:
        k=r["task"],r["strategy"]
        need(k not in scores and r["scene"]==tasks.get(k[0]) and r["status"] in valid,
             "unexpected result in recorded stage")
        scores[k]=r["status"]=="MATCH"
    need(set(scores)=={(t,a) for t in tasks for a in (candidate,*controls)},
         "incomplete stage evidence")
    reports={}
    for control in controls:
        gain=[t for t in tasks if scores[t,candidate] and not scores[t,control]]
        loss=[t for t in tasks if scores[t,control] and not scores[t,candidate]]
        reports[control]={"recovered":gain,"new_failures":loss,"net_gain":len(gain)-len(loss)}
    passes=all(not r["new_failures"] and r["net_gain"]>=plan["min_gain"] for r in reports.values())
    return {"passes":passes,"comparisons":reports}


def qualify(plan,data,sha,dev,dest):
    raw_dev=raw(dev/"suite.json",OBS_MAX)
    need(raw(dev/"SEALED.sha256",65)==(digest(raw_dev)+"\n").encode("ascii"),"development seal mismatch")
    record=options(raw_dev)
    maps={scene:raw(dev/(scene+"-map.json"),META_MAX) for scene in ("csv","jsonl")}
    policy=raw(dev/"policy.json",META_MAX)
    verify_protocol(data,maps,policy,required=True)
    need(record.get("schema")=="darwin.lab-development-suite.v1" and record.get("split")=="dev"
         and record.get("frozen_sha256")==sha and record.get("maps_sha256")==bind(maps)
         and record.get("policy_sha256")==digest(policy)
         and set(strategy_count(policy))=={"as-declared","identity","source-order"},
         "development evidence does not match this benchmark")
    dev_work=3*sum(t["split"]=="dev" for t in plan["tasks"])
    need(record.get("planned")==dev_work and 2*dev_work<=plan["max_evaluations"],
         "insufficient budget for independent development replay")
    with TemporaryDirectory(prefix="darwin-dev-recheck-") as tmp:
        replay=suite(plan,data,sha,maps,policy,Path(tmp)/"check")
        need(canon(replay)==raw_dev,"development result differs from replay")
    start=compare_stage(plan,replay["cases"],"dev")
    result={"status":"NO_WINNER","dev":start, "dev_report_sha256":digest(raw_dev),
            "provenance":"DETERMINISTIC_ONLY","selected":None,"proposed":None}
    dest.mkdir(mode=0o700)
    if start["passes"]:
        result.update(status="ROLLBACK",proposed="as-declared")
        used=2*dev_work
        for split in ("holdout","final"):
            n=3*sum(t["split"]==split for t in plan["tasks"])
            if used+n>plan["max_evaluations"]:
                result["budget_blocked_at"]=split
                break
            done=suite(plan,data,sha,maps,policy,dest/split,split=split)
            used+=n
            score=compare_stage(plan,done["cases"],split)
            result[split]=score
            if not score["passes"]:
                break
        else:
            result.update(status="CONFIRMED_DETERMINISTIC",selected="as-declared")
    encoded=canon(result)
    put(dest/"qualification.json",encoded)
    marker(dest/"SEALED.sha256",encoded)
    return result


def main(argv=None):
    tokens=list(sys.argv[1:] if argv is None else argv)
    if tokens[:1]==["csv"]:
        from .csv_workflow import main as run_csv
        saved=sys.argv[1:]
        try:
            sys.argv[1:]=tokens[1:]
            return run_csv()
        finally:
            sys.argv[1:]=saved
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version",action="version",version=__version__)
    sub=parser.add_subparsers(dest="command",required=True)
    for name,args in (
        ("freeze",("plan","inputs","artifacts","scoring","destination")),
        ("reserve",("frozen","task","arm")),
        ("suite",("frozen","csv_map","jsonl_map","policy","destination")),
        ("qualify",("frozen","development","destination")),
        ("candidates",("frozen","task","map","policy","destination")),("assess",("frozen","destination")),
        ("select",("frozen","assessment","artifact","destination")),
        ("restore",("frozen","destination")),
    ):
        p=sub.add_parser(name)
        for arg in args:
            p.add_argument(arg,type=str if arg in {"task","arm"} else Path)
        if name=="freeze":
            p.add_argument("--csv-map",type=Path)
            p.add_argument("--jsonl-map",type=Path)
            p.add_argument("--policy",type=Path)
        if name=="assess":
            p.add_argument("--observations",type=Path)
    sub.add_parser("csv",help="standalone r2 CSV workflow")
    a=parser.parse_args(tokens)
    try:
        if a.command=="freeze":
            plan_bytes=raw(a.plan,PLAN_MAX)
            plan=options(plan_bytes)
            known,tasks=layout(plan)
            decision(plan,[])
            from .optimizer import parse
            for row in tasks.values():
                parse(row["scene"],row["expected"])
            data={"plan.json":plan_bytes,"scoring.bin":raw(a.scoring,ARTIFACT_MAX)}
            need(digest(data["scoring.bin"])==plan["scoring_sha256"],"scoring digest mismatch")
            additions=(a.csv_map,a.jsonl_map,a.policy)
            need(all(additions) or not any(additions),"all development configuration files are required together")
            if all(additions):
                config={k:raw(p,META_MAX) for k,p in zip(PROTOCOL,additions)}
                from .csv_workflow import mapping
                from .notices import plan_map
                mapping(config[PROTOCOL[0]])
                plan_map(config[PROTOCOL[1]])
                strategy_count(config[PROTOCOL[2]])
                data.update(config)
            total=sum(map(len,data.values()))
            for name,files,limit in (
                ("input",[(t,a.inputs/(t+".input"),row["input_sha256"]) for t,row in tasks.items()],CSV_MAX),
                ("arm",[(i,a.artifacts/(i+".bin"),hash_) for i,hash_ in known.items()],ARTIFACT_MAX),
            ):
                for item,path,hash_ in files:
                    d=raw(path,limit)
                    need(digest(d)==hash_, "declared source digest mismatch")
                    total+=len(d)
                    need(total<=64*1024*1024,"total freeze limit exceeded")
                    data[f"{name}-{item}.bin"]=d
            result={"frozen_sha256":export(a.destination,data,"darwin.lab-frozen.v1")}
        else:
            data,sha,plan,known=frozen(a.frozen)
            if a.command=="reserve":
                result=reserve(a.frozen,sha,plan,a.task,a.arm)
            elif a.command=="qualify":
                result=qualify(plan,data,sha,a.development,a.destination)
            elif a.command=="suite":
                result=suite(plan,data,sha,{"csv":raw(a.csv_map,META_MAX),"jsonl":raw(a.jsonl_map,META_MAX)},
                             raw(a.policy,META_MAX),a.destination)
            elif a.command=="candidates":
                tasks={t["id"]:t for t in plan["tasks"]}
                need(a.task in tasks and tasks[a.task]["split"]=="dev","only development inputs can run")
                work=data[task_path(a.task)]
                m, policy=raw(a.map,META_MAX),raw(a.policy,META_MAX)
                if all(x in data for x in PROTOCOL):
                    bound=PROTOCOL[0] if tasks[a.task]["scene"]=="csv" else PROTOCOL[1]
                    need(m==data[bound] and policy==data[PROTOCOL[2]],
                         "configuration differs from preregistered bytes")
                choices=strategy_count(policy)
                need(len(choices)<=plan["max_evaluations"],"development candidate budget exhausted")
                result=task_run(tasks[a.task],work,m,policy,a.destination)
            elif a.command=="assess":
                obs=raw(a.observations,OBS_MAX) if a.observations else b"[]\n"
                report,result=evaluated(sha,plan,obs)
                export(a.destination,{"observations.json":obs,"report.json":report},"darwin.lab-assessment.v1")
            elif a.command=="restore":
                restore=canon({"frozen_sha256":sha,"arm":plan["baseline"],"action":"RESTORED_COPY"})
                export(a.destination,{"artifact.bin":data[arm_path(plan["baseline"])],"action.json":restore},"darwin.lab-export.v1")
                result={"status":"RESTORED_COPY"}
            else:
                old,_=unpack(a.assessment,{"observations.json":OBS_MAX,"report.json":OBS_MAX},
                             "darwin.lab-assessment.v1")
                report,computed=evaluated(sha,plan,old["observations.json"])
                need(old["report.json"]==report and computed["status"]=="ADOPT","no reproducible adoption decision")
                candidate=raw(a.artifact,ARTIFACT_MAX)
                selected=computed["selected"]
                need(selected in known and digest(candidate)==known[selected],"selected artifact digest mismatch")
                proposal=canon({"frozen_sha256":sha,"assessment_report_sha256":digest(report),
                                "arm":selected,"action":"EXPORTED_PROPOSAL","provenance":"USER_ATTESTED_NOT_AUTHENTICATED"})
                export(a.destination,{"artifact.bin":candidate,"action.json":proposal},"darwin.lab-export.v1")
                result={"status":"EXPORTED_PROPOSAL","arm":selected}
    except (InputError,OSError,ValueError,TypeError,KeyError,RecursionError,sqlite3.Error):
        print("Darwin could not complete the local operation; existing outputs were not replaced.",file=sys.stderr)
        return 2
    sys.stdout.buffer.write(canon(result))
    return 0


if __name__=="__main__":
    raise SystemExit(main())
