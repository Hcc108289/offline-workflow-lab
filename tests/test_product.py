"""Local synthetic product-path test: not independent or actual model evidence."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import unittest
from tempfile import TemporaryDirectory

ROOT=Path(__file__).resolve().parents[1]
def h(raw): return sha256(raw).hexdigest()
def write(p,d):
    p.write_text(json.dumps(d,ensure_ascii=False),encoding="utf-8")
def exercise(base):
    incoming=base/"inputs"; incoming.mkdir()
    artifacts=base/"arms"; artifacts.mkdir()
    scoring=base/"scoring"; scoring.write_bytes(b"frozen synthetic oracle")
    roles=["old","no-skill","expert","mature"]
    for a in roles: (artifacts/(a+".bin")).write_bytes(("synthetic "+a).encode())
    csv_map=base/"csv-map.json"
    json_map=base/"jsonl-map.json"
    policy=base/"policy.json"
    write(csv_map,{"schema":"darwin.csv-map.v1","columns":[{"from":"date","to":"literal"},{"from":"id","to":"student"}]})
    write(json_map,{"schema":"darwin.jsonl-map.v1","columns":[{"from":"id","to":"record"}]})
    strategies=["as-declared","source-order","identity"]
    write(policy,{"schema":"darwin.csv-experiment.v1","max_candidates":3,"strategies":strategies})
    tasks=[]
    for split in ("dev","holdout","final"):
        for scene in ("csv","jsonl"):
            name=split+"-"+scene
            src=b'id,date\n00123,03/04\n' if scene=="csv" else b'{"id":"00123","x":1.0,"y":1e-99,"z":9007199254740993934}\n'
            expected=('literal,student\n03/04,00123\n' if scene=="csv" else
                      '{"record":"00123","x":1.0,"y":1e-99,"z":9007199254740993934}\n')
            (incoming/(name+".input")).write_bytes(src)
            tasks.append(dict(id=name,input_sha256=h(src),expected=expected,scene=scene,split=split))
    plan=base/"plan.json"
    payload=dict(model="not-run-demo",config="1"*64,strong=["mature"],baseline="old",
      scoring_sha256=h(scoring.read_bytes()),max_evaluations=24,min_gain=1,tasks=tasks,
      caps=dict(calls=1,context_tokens=32,output_tokens=32,tool_calls=0),
      arms=[{"id":a,"sha256":h((artifacts/(a+".bin")).read_bytes())} for a in roles])
    write(plan,payload)
    def cli(*args, rc=0):
        r=subprocess.run([sys.executable,"-B","-S","-m","darwin_lab",*map(str,args)],cwd=ROOT,capture_output=True)
        assert r.returncode==rc, (args,r.returncode,r.stdout,r.stderr)
        return json.loads(r.stdout) if rc==0 else None
    prereg=("--csv-map",csv_map,"--jsonl-map",json_map,"--policy",policy)
    frozen=base/"frozen"
    cli("freeze",plan,incoming,artifacts,scoring,frozen,*prereg)
    assert cli("reserve",frozen,"dev-jsonl","old")["status"]=="RESERVED"
    cli("reserve",frozen,"dev-jsonl","old",rc=2)
    cli("candidates",frozen,"holdout-csv",csv_map,policy,base/"early",rc=2)
    not_run=base/"assessment"
    assert cli("assess",frozen,not_run)["status"]=="NOT_RUN"
    cli("select",frozen,not_run,artifacts/"expert.bin",base/"selected",rc=2)
    restore=base/"restored"
    cli("restore",frozen,restore)
    assert (restore/"artifact.bin").read_bytes()==(artifacts/"old.bin").read_bytes()
    cli("restore",frozen,restore,rc=2)
    dev=base/"dev"
    assert cli("suite",frozen,csv_map,json_map,policy,dev)["planned"]==6
    altered_map=base/"same-map-different-bytes.json"
    altered_map.write_bytes(csv_map.read_bytes()+b" ")
    cli("suite",frozen,altered_map,json_map,policy,base/"different-map",rc=2)
    assert not (base/"different-map").exists()
    exploratory=base/"unregistered"
    cli("freeze",plan,incoming,artifacts,scoring,exploratory)
    example=base/"exploratory-run"
    assert cli("suite",exploratory,csv_map,json_map,policy,example)["registered_configuration"] is False
    cli("qualify",exploratory,example,base/"no-prereg",rc=2)
    assert not (base/"no-prereg").exists()
    exact=dev/"case-dev-jsonl"/"as-declared"/"output.jsonl"
    assert exact.read_bytes()==tasks[1]["expected"].encode()
    confirmed=base/"qualify"
    assert cli("qualify",frozen,dev,confirmed)["status"]=="CONFIRMED_DETERMINISTIC"
    original=(dev/"suite.json").read_bytes()
    altered=json.loads(original)
    altered["cases"][0]["status"]="MISMATCH"
    d=json.dumps(altered).encode()
    (dev/"suite.json").write_bytes(d)
    (dev/"SEALED.sha256").write_text(h(d)+"\n")
    cli("qualify",frozen,dev,base/"tampered",rc=2)
    assert not (base/"tampered").exists()
    # In a separate frozen design, only the holdout CSV favors the reference.
    by_group=[({**t,"expected":"student,literal\n00123,03/04\n"}
               if t["id"]=="holdout-csv" else t) for t in tasks]
    write(plan,{**payload,"tasks":by_group})
    rollback=base/"rollback-freeze"
    cli("freeze",plan,incoming,artifacts,scoring,rollback,*prereg)
    after_dev=base/"rollback-dev"
    cli("suite",rollback,csv_map,json_map,policy,after_dev)
    review=base/"rollback-review"
    assert cli("qualify",rollback,after_dev,review)["status"]=="ROLLBACK"
    assert not (review/"final").exists()
    # With a development tie no protected case may be executed.
    tied_tasks=[({**t,"expected":"student,literal\n00123,03/04\n"}
                 if t["id"]=="dev-csv" else t) for t in tasks]
    write(plan,{**payload,"tasks":tied_tasks})
    tied=base/"tied-freeze"
    cli("freeze",plan,incoming,artifacts,scoring,tied,*prereg)
    tied_dev=base/"tied-dev"
    cli("suite",tied,csv_map,json_map,policy,tied_dev)
    tied_review=base/"tied-review"
    assert cli("qualify",tied,tied_dev,tied_review)["status"]=="NO_WINNER"
    assert not (tied_review/"holdout").exists()
    # Same honest task set but insufficient total budget for the first dev batch.
    write(plan,{**payload,"max_evaluations":5})
    tiny=base/"tiny"
    cli("freeze",plan,incoming,artifacts,scoring,tiny,*prereg)
    cli("suite",tiny,csv_map,json_map,policy,base/"overbudget",rc=2)
    assert not (base/"overbudget").exists()
    (tiny/"SEALED.sha256").unlink()
    cli("restore",tiny,base/"incomplete",rc=2)

class ProductTest(unittest.TestCase):
    def test_fictional_product_flow(self):
        with TemporaryDirectory(prefix="darwin-product-") as temp:
            exercise(Path(temp))


if __name__=="__main__":
    unittest.main()
