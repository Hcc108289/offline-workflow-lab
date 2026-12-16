"""Preserve JSON types and values while explicitly renaming top-level keys."""
import json
from dataclasses import dataclass

from .csv_workflow import (InputError,META_MAX,canon,digest,marker,need,options,
                           put,text,STRATEGIES)

MAP = "darwin.jsonl-map.v1"


@dataclass(frozen=True)
class _Number:
    token: str


def _pairs(items):
    d=dict(items)
    need(len(d)==len(items),"duplicate JSON key")
    return d


def _nonfinite(_):
    raise InputError("nonfinite JSON number")


def records(raw):
    lines=text(raw).split("\n")
    if lines[-1:]==[""]:
        lines.pop()
    need(1<=len(lines)<=10000,"invalid JSONL length")
    out=[json.loads(line,object_pairs_hook=_pairs,parse_int=_Number,parse_float=_Number,
                    parse_constant=_nonfinite) for line in lines]
    need(all(isinstance(o,dict) for o in out),"JSONL rows must be objects")
    return out


def _serialize(item):
    if isinstance(item,_Number):
        return item.token
    if isinstance(item,dict):
        return "{"+",".join(_serialize(k)+":"+_serialize(v) for k,v in item.items())+"}"
    if isinstance(item,list):
        return "["+",".join(map(_serialize,item))+"]"
    return json.dumps(item,ensure_ascii=False,allow_nan=False,separators=(",",":"))


def plan_map(raw):
    plan=options(raw)
    need(isinstance(plan,dict) and set(plan)=={"schema","columns"}
        and plan["schema"] in {MAP,"darwin.csv-map.v1"},"invalid JSONL map")
    cols=plan["columns"]
    need(isinstance(cols,list) and len(cols)<=256,"invalid mapping size")
    for col in cols:
        need(isinstance(col,dict) and set(col)=={"from","to"} and all(
            isinstance(v,str) and 1<=len(v)<=1024 and "\0" not in v for v in col.values()),"invalid key mapping")
    need(len({col["from"] for col in cols})==len(cols),"duplicate source selection")
    return cols


def execute(source,map_bytes):
    columns=plan_map(map_bytes)
    originals=records(source)
    known={x["from"] for x in columns}
    converted=[]
    for row in originals:
        need(known<=row.keys(),"mapped key missing")
        ordered=[(x["to"],row[x["from"]]) for x in columns]
        ordered += [(k,v) for k,v in row.items() if k not in known]
        out=dict(ordered)
        need(len(out)==len(ordered),"result key collision")
        converted.append(out)
    output=("".join(_serialize(r)+"\n" for r in converted)).encode("utf-8")
    need(records(output)==converted,"result did not preserve JSONL values")
    return output, {"input_sha256":digest(source),"map_sha256":digest(map_bytes),
                    "output_sha256":digest(output),"records":len(converted)}


def experiment_jsonl(source,map_bytes,policy_bytes,dest):
    columns=plan_map(map_bytes)
    p=options(policy_bytes)
    need(isinstance(p,dict) and set(p)=={"schema","max_candidates","strategies"}
         and p["schema"]=="darwin.csv-experiment.v1","invalid strategy policy")
    limit,choices=p["max_candidates"],p["strategies"]
    need(type(limit) is int and 1<=limit<=8 and isinstance(choices,list) and 1<=len(choices)<=limit
         and all(isinstance(x,str) and x in STRATEGIES for x in choices)
         and len(set(choices))==len(choices),"invalid candidate budget")
    order={k:i for i,k in enumerate(records(source)[0])}
    dest.mkdir(mode=0o700)
    for name,data in (("input.jsonl",source),("map.json",map_bytes),("policy.json",policy_bytes)):
        put(dest/name,data)
    summaries=[]
    for strategy in choices:
        m=map_bytes if strategy=="as-declared" else canon({"schema":MAP,"columns":(
             sorted(columns,key=lambda x:order.get(x["from"],len(order))) if strategy=="source-order" else [])})
        write=dest/strategy
        write.mkdir(mode=0o700)
        put(write/"map.json",m)
        try:
            output,r=execute(source,m)
            second,_=execute(source,m)
            need(output==second,"nondeterministic output")
        except (ValueError,RecursionError,ArithmeticError):
            r={"status":"REJECTED","map_sha256":digest(m)}
        else:
            put(write/"output.jsonl",output)
            r["status"]="REPLAY_MATCH"
        result=canon(r)
        put(write/"receipt.json",result)
        marker(write/"SEALED.sha256",result)
        summaries.append({"strategy":strategy,**r})
    out={"schema":"darwin.jsonl-experiment.v1","selected":None,"results":summaries}
    data=canon(out)
    put(dest/"experiment.json",data)
    marker(dest/"SEALED.sha256",data)
    return out
