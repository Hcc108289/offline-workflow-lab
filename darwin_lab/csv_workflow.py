"""Deterministic, local CSV mapping and replay. No model or outbound services."""
import argparse
import csv
import hashlib
import io
import json
from pathlib import Path
import stat
import sys

CSV_MAX = 4 * 1024 * 1024
META_MAX = 64 * 1024
OBJ_MAX = 8 * CSV_MAX
FIELD_MAX = 1024 * 1024
MAP = "darwin.csv-map.v1"
POLICY = "darwin.csv-experiment.v1"
STRATEGIES = ("as-declared", "source-order", "identity")


class InputError(ValueError):
    pass


def need(condition, message):
    if not condition:
        raise InputError(message)


def raw(path, limit):
    info = path.lstat()
    need(stat.S_ISREG(info.st_mode) and info.st_size <= limit, "invalid file type or size")
    with path.open("rb") as f:
        data = f.read(limit + 1)
    need(len(data) == info.st_size, "file changed while reading")
    return data


def digest(data):
    return hashlib.sha256(data).hexdigest()


def canon(data):
    return (json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")


def text(data):
    s = data.decode("utf-8-sig")
    need("\0" not in s, "NUL is not allowed")
    return s


def options(data):
    def pairs(items):
        result = dict(items)
        need(len(result) == len(items), "duplicate JSON key")
        return result
    return json.loads(text(data), object_pairs_hook=pairs)


def csv_values(data):
    s = text(data)
    # Python csv strict mode does not reject a quote in an unquoted field.
    START, PLAIN, IN_QUOTE, CLOSED = range(4)
    state = START
    for c in s:
        if state == IN_QUOTE:
            if c == '"':
                state = CLOSED
        elif state == CLOSED:
            if c == '"':
                state = IN_QUOTE
            elif c in ",\r\n":
                state = START
            else:
                raise InputError("unexpected character after closing quote")
        elif c in ",\r\n":
            state = START
        elif c == '"':
            need(state == START,"quote inside an unquoted field")
            state = IN_QUOTE
        else:
            state = PLAIN
    need(state != IN_QUOTE,"unclosed quote")
    csv.field_size_limit(FIELD_MAX)
    reader = csv.reader(io.StringIO(s,newline=""), strict=True)
    head = next(reader, [])
    need(1 <= len(head) <= 256 and all(head) and len(set(head)) == len(head), "invalid CSV header")
    rows = []
    for row in reader:
        need(len(row) == len(head), "record width mismatch")
        need(len(rows) < 10000, "too many records")
        rows.append(row)
    return head,rows


def mapping(data):
    obj = options(data)
    need(isinstance(obj,dict) and set(obj)=={"schema","columns"} and obj["schema"]==MAP, "invalid mapping")
    entries = obj["columns"]
    need(isinstance(entries,list) and len(entries)<=256, "invalid mapping size")
    for e in entries:
        need(isinstance(e,dict) and set(e)=={"from","to"}, "invalid column mapping")
        for name in e.values():
            need(isinstance(name,str) and 1<=len(name)<=1024 and "\0" not in name, "invalid mapping name")
            name.encode("utf-8")
    need(len({e["from"] for e in entries})==len(entries),"duplicate source selection")
    return obj


def transform(csv_data, map_data):
    obj = mapping(map_data)
    head, rows = csv_values(csv_data)
    indexes = {h:i for i,h in enumerate(head)}
    selected = obj["columns"]
    used = {e["from"] for e in selected}
    need(used <= indexes.keys(), "mapped column missing")
    passthrough = [name for name in head if name not in used]
    all_columns = selected + [{"from":name,"to":name} for name in passthrough]
    names = [e["to"] for e in all_columns]
    need(len(set(names)) == len(names), "result header collision")
    order = [indexes[e["from"]] for e in all_columns]
    dest = io.StringIO(newline="")
    writer = csv.writer(dest)
    # A bare leading U+FEFF would be interpreted as an encoding BOM on replay.
    if names[0].startswith("\ufeff"):
        csv.writer(dest, quoting=csv.QUOTE_ALL).writerow(names)
    else:
        writer.writerow(names)
    row_checks = []
    for n, row in enumerate(rows,1):
        v = [row[i] for i in order]
        writer.writerow(v)
        row_checks.append({"record":n, "source_sha256":digest(canon(row)), "result_sha256":digest(canon(v))})
    output = dest.getvalue().encode("utf-8")
    # An output can legitimately exceed the input byte limit because of quoting
    # or CRLF normalization. The structural and per-field limits still apply.
    output_head, output_rows = csv_values(output)
    need(output_head == names and len(output_rows) == len(rows)
         and all(expected == actual for expected, actual in
                 zip(([row[i] for i in order] for row in rows), output_rows)),
         "result did not preserve the declared field values")
    receipt = {"schema":"darwin.csv-receipt.v1","input_sha256":digest(csv_data),
               "map_sha256":digest(map_data),"output_sha256":digest(output),
               "records":len(rows),"columns":[{"source_position":i+1,"output_position":j+1,
                    "renamed":e["from"]!=e["to"]} for j,(i,e) in enumerate(zip(order,all_columns))],
               "passthrough":[indexes[x]+1 for x in passthrough],"row_checks":row_checks}
    return output,receipt


def put(path, data):
    with path.open("xb") as f:
        f.write(data)


def marker(path, data):
    put(path, (digest(data)+"\n").encode("ascii"))


def save(root, csv_data, map_data, output, receipt):
    root.mkdir(mode=0o700)
    for p,data in (("input.csv",csv_data),("map.json",map_data),("output.csv",output),("receipt.json",canon(receipt))):
        put(root/p,data)
    marker(root/"SEALED.sha256",canon(receipt))


def checked(root):
    csv_data=raw(root/"input.csv",CSV_MAX)
    map_data=raw(root/"map.json",META_MAX)
    output,receipt=transform(csv_data,map_data)
    encoded=canon(receipt)
    need(raw(root/"SEALED.sha256",65)==(digest(encoded)+"\n").encode("ascii"), "seal mismatch")
    need(raw(root/"receipt.json",OBJ_MAX)==encoded and raw(root/"output.csv",OBJ_MAX)==output,
         "saved data differs from replay")
    return csv_data,receipt


def candidates(csv_data, base_data, policy_data):
    base=mapping(base_data)
    p=options(policy_data)
    need(isinstance(p,dict) and set(p)=={"schema","max_candidates","strategies"}
        and p["schema"]==POLICY,"invalid experiment policy")
    cap, choices=p["max_candidates"],p["strategies"]
    need(type(cap) is int and 1<=cap<=8 and isinstance(choices,list) and 1<=len(choices)<=cap
         and all(isinstance(s,str) and s in STRATEGIES for s in choices)
         and len(set(choices))==len(choices), "invalid candidate budget")
    headers,_=csv_values(csv_data)
    positions={name:i for i,name in enumerate(headers)}
    for name in choices:
        if name=="as-declared":
            yield name,base_data
        elif name=="source-order":
            reordered=sorted(base["columns"],key=lambda e: positions.get(e["from"],len(positions)))
            yield name,canon({"schema":MAP,"columns":reordered})
        else:
            yield name,canon({"schema":MAP,"columns":[]})


def experiment(source, base, policy, dst):
    planned=list(candidates(source,base,policy))
    dst.mkdir(mode=0o700)
    for name,data in (("input.csv",source),("base-map.json",base),("policy.json",policy)):
        put(dst/name,data)
    out=[]
    for name,m in planned:
        try:
            result,report=transform(source,m)
        except InputError as e:
            put(dst/(name+"-rejected-map.json"),m)
            out.append({"strategy":name,"status":"REJECTED","map_sha256":digest(m),"reason":str(e)})
        else:
            save(dst/name,source,m,result,report)
            checked(dst/name)
            out.append({"strategy":name,"status":"REPLAY_MATCH","map_sha256":digest(m),
                        "receipt_sha256":digest(canon(report))})
    record={"schema":"darwin.csv-experiment-report.v1","input_sha256":digest(source),
            "base_map_sha256":digest(base),"policy_sha256":digest(policy),"selected":None,"results":out}
    d=canon(record)
    put(dst/"experiment.json",d)
    marker(dst/"SEALED.sha256",d)
    return record


def main():
    p=argparse.ArgumentParser(description=__doc__)
    s=p.add_subparsers(dest="action",required=True)
    for name,args in (("run",("source","map","destination")),("verify",("run",)),
                      ("rollback",("run","destination")),("experiment",("source","map","policy","destination"))):
        q=s.add_parser(name)
        for arg in args:
            q.add_argument(arg,type=Path)
    a=p.parse_args()
    try:
        if a.action=="run":
            source, m=raw(a.source,CSV_MAX),raw(a.map,META_MAX)
            output,r=transform(source,m)
            save(a.destination,source,m,output,r)
            result={"status":"SEALED","records":r["records"],"receipt_sha256":digest(canon(r))}
        elif a.action=="experiment":
            result=experiment(raw(a.source,CSV_MAX),raw(a.map,META_MAX),raw(a.policy,META_MAX),a.destination)
        else:
            source,r=checked(a.run)
            if a.action=="rollback":
                a.destination.mkdir(mode=0o700)
                put(a.destination/"input.csv",source)
            result={"status":"REPLAY_MATCH" if a.action=="verify" else "ORIGINAL_EXPORTED","records":r["records"]}
    except InputError as e:
        print(str(e),file=sys.stderr)
        return 2
    except (OSError, ValueError, csv.Error, RecursionError):
        print("could not complete local operation",file=sys.stderr)
        return 2
    print(canon(result).decode("utf-8"),end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
