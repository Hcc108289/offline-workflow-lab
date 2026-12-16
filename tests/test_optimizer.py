import hashlib
import unittest
from darwin_lab.optimizer import METERS, SCENES, SPLITS, decide, parse

def sha(s):
    return hashlib.sha256(s.encode()).hexdigest()

def fixture():
    plan = dict(model="synthetic-contract-only", config=sha("config"),
                scoring_sha256=sha("oracle-policy"), baseline="old", strong=["expert"],
                max_evaluations=100, min_gain=1, caps=dict.fromkeys(METERS, 1),
                arms=[{"id":a,"sha256":sha(a)} for a in ("old","drop","tool","expert")],
                tasks=[], ablations=[["drop","old"],["tool","drop"]])
    rows = []
    for stage in SPLITS:
        for scene in SCENES:
            for index in (0,1):
                t = f"{stage}-{scene}-{index}"
                right = "id,x\n001,03/04\n" if scene == "csv" else '{"id":"001","n":1}\n'
                wrong = "id,x\n1,03/04\n" if scene == "csv" else '{"id":"001","n":true}\n'
                plan["tasks"].append(dict(id=t, scene=scene, split=stage, input_sha256=sha(t), expected=right))
                for a in ("old","drop","tool","expert") if stage == "dev" else ("old","tool","expert"):
                    good = a == "tool" or (a in {"old","expert"} and index == 0)
                    rows.append(dict(task=t, arm=a, model=plan["model"], config=plan["config"],
                                artifact_sha256=sha(a), input_sha256=sha(t),
                                scoring_sha256=plan["scoring_sha256"], usage=dict.fromkeys(METERS,1),
                                output=right if good else wrong))
    return plan, rows


class GateTest(unittest.TestCase):
    def test_full_stages_and_cost(self):
        p, r = fixture()
        self.assertEqual(decide(p, [])["status"], "NOT_RUN")
        result = decide(p, r)
        self.assertEqual((result["status"],result["selected"]), ("ADOPT","tool"))
        self.assertTrue(result["beats_all_strong"])
        self.assertEqual(result["evaluations"], len(r))
        self.assertEqual(result["ablation"][0]["new_failures"], ["dev-csv-0","dev-jsonl-0"])
        p["max_evaluations"] = len(r)-1
        with self.assertRaises(ValueError):
            decide(p,r)

    def test_tie_does_not_score_either_protected_split(self):
        p,r = fixture()
        for t in p["tasks"]:
            if t["split"] != "dev":
                t["expected"] = "deliberately unreadable oracle text"
        for row in r:
            if row["arm"] == "drop":
                row["output"] = next(x["expected"] for x in p["tasks"] if x["id"] == row["task"])
        result = decide(p,r)
        self.assertEqual((result["status"],result["selected"]), ("NO_WINNER","old"))
        self.assertNotIn("holdout", result["stages"])

    def test_holdout_regression_rolls_back_without_final(self):
        p,r = fixture()
        delrow = next(x for x in r if x["task"] == "holdout-csv-0" and x["arm"] == "tool")
        delrow["usage"]["tool_calls"] = 2
        result = decide(p,r)
        self.assertEqual((result["status"],result["selected"]), ("ROLLBACK","old"))
        self.assertNotIn("final", result["stages"])
        self.assertEqual(result["stages"]["holdout"]["baseline"]["new_failures"], ["holdout-csv-0"])

    def test_missing_and_verification_fields(self):
        p,r = fixture()
        self.assertEqual(decide(p,r[:-1])["status"], "BLOCKED")
        for k,v in (("model","different"),("config",sha("different")),
                    ("artifact_sha256",sha("different")),("input_sha256",sha("different")),
                    ("scoring_sha256",sha("different")),("usage",dict.fromkeys(METERS,0))):
            damaged = [dict(r[0],**{k:v}),*r[1:]]
            with self.assertRaises(ValueError):
                decide(p,damaged)
        with self.assertRaises(ValueError):
            decide(p,[*r,r[0]])

    def test_independent_strong_label_and_type(self):
        p,r = fixture()
        for row in r:
            if row["arm"] == "expert" and not row["task"].startswith("dev"):
                row["output"] = next(x["expected"] for x in p["tasks"] if x["id"] == row["task"])
        result = decide(p,r)
        self.assertEqual((result["status"], result["selected"]), ("INSUFFICIENT", "old"))
        self.assertFalse(result["beats_all_strong"])
        p["strong"] = []
        result = decide(p, r)
        self.assertEqual((result["status"], result["selected"]), ("INSUFFICIENT", "old"))
        self.assertIsNone(result["beats_all_strong"])
        self.assertNotEqual(parse("jsonl",'{"n":true}'),parse("jsonl",'{"n":1}'))
        self.assertEqual(parse("jsonl",'{"n":1.0,"c":"001"}'),parse("jsonl",'{"c":"001","n":1}'))
        for s in ('{"a":0,"a":1}', '{"a":NaN}', '[]'):
            with self.assertRaises(ValueError):
                parse("jsonl",s)

if __name__ == "__main__":
    unittest.main()
