"""Run the public, two-domain Darwin teaching experiment locally.

Usage from the source root: python -B examples/demo.py NEW_DIR
The actual CSV and JSONL candidates are run and scored against the authored
examples. This demonstration does not start a model or supply model observations.
"""
from __future__ import annotations

from argparse import ArgumentParser
from hashlib import sha256
from html import escape
from pathlib import Path
import json
import os
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
LAB=ROOT/"darwin_lab"
FIX=Path(__file__).resolve().parent/"fixtures"
SCENES=("csv","jsonl")
SPLITS=("dev","holdout","final")
ARMS=("keep","remove-repeat","typed-tool","local-source","expert")
DEMO_MODEL="no-run-teaching"
STRATEGIES=("as-declared","source-order","identity")


def check(value, message):
    if not value:
        raise ValueError(message)


def digest(p):
    return sha256(p.read_bytes()).hexdigest()


def put(p,b):
    with p.open("xb") as f:
        f.write(b)


def save(p,obj):
    put(p,(json.dumps(obj,ensure_ascii=False,sort_keys=True,indent=2)+"\n").encode())


def invoke(*args, code=0):
    env = dict(os.environ, PYTHONUTF8="1", PYTHONNOUSERSITE="1")
    env.pop("PYTHONPATH", None)
    p=subprocess.run([sys.executable,"-B","-m","darwin_lab",*map(str,args)],
                     cwd=ROOT,env=env,capture_output=True,stdin=subprocess.DEVNULL,timeout=35)
    check(p.returncode==code,"lab command did not reproduce the expected exit: "+args[0])
    if code:
        check(not p.stdout,"a refused operation published a result")
        return None
    check(not p.stderr,"unexpected local diagnostic: "+args[0])
    return json.loads(p.stdout)


def make_plan(root):
    inputs=root/"inputs"
    inputs.mkdir()
    arms=[]
    for a in ARMS:
        path=FIX/"arms"/(a+".bin")
        arms.append({"id":a,"sha256":digest(path)})
    tasks=[]
    for scene in SCENES:
        for split in SPLITS:
            task=scene+"-"+split
            source=FIX/scene/(split+".input")
            reference=FIX/scene/(split+".expected")
            put(inputs/(task+".input"),source.read_bytes())
            tasks.append({"id":task,"scene":scene,"split":split,"input_sha256":digest(source),
                          "expected":reference.read_bytes().decode("utf-8")})
    cfg=FIX/"config.json"
    plan={"model":DEMO_MODEL,"config":digest(cfg),"scoring_sha256":digest(LAB/"optimizer.py"),
          "arms":arms,"baseline":"keep","strong":["expert"],"ablations":[["remove-repeat","keep"]],
          "caps":{"calls":1,"context_tokens":4096,"output_tokens":1024,"tool_calls":1},
          "tasks":tasks,"max_evaluations":24,"min_gain":1}
    file=root/"plan.json"
    save(file,plan)
    return file,inputs


CSS="""
:root{--ink:#213744;--muted:#4a626b;--line:#cbd7db;--paper:#fffefd;--active:#095963;--mist:#e9f2ef;--pause:#8b4527;--warm:#fbefe9;color-scheme:light}
*{box-sizing:border-box}
body{margin:0;background:#eef2f1;color:var(--ink);font:16px/1.65 "Segoe UI","PingFang SC","Microsoft YaHei","Noto Sans CJK SC",sans-serif;overflow-wrap:anywhere}
main{max-width:980px;margin:1.7rem auto;background:var(--paper);padding:1.45rem clamp(1rem,5vw,3.45rem);border-top:5px solid var(--ink)}
header,footer{display:flex;justify-content:space-between;gap:.5rem 1rem;flex-wrap:wrap;align-items:baseline}
header{border-bottom:1px solid var(--line);padding-bottom:.7rem}
header b{font:700 1.1rem Georgia,serif}
header span,footer,.tag,small{color:var(--muted);font-size:.86rem}
h1,h2,h3,p,dl,dd{margin:0}
h1{font:700 clamp(1.65rem,4.3vw,2.5rem)/1.32 "Songti SC","Noto Serif CJK SC","STSong",serif;margin:1.35rem 0 .35rem}
h2{font-size:1.13rem}
h3{font-size:.99rem}
.band{display:grid;grid-template-columns:1fr 1fr;gap:.4rem;margin:1rem 0 1.15rem}
.card{background:var(--mist);border-left:4px solid var(--active);padding:.75rem .95rem;font-size:.94rem}
.card.wait{background:var(--warm);border-color:var(--pause)}
.card h2{margin-bottom:.18rem;color:var(--active)}
.card.wait h2{color:var(--pause)}
.card b{font-weight:700}
.sheet{border-top:1px solid var(--line);padding-top:.72rem;margin-top:1.25rem}
.sheet p{margin:.35rem 0}
.scenes{display:grid;grid-template-columns:1fr 1fr;gap:.8rem;margin-top:.6rem}
.scenes article{border-bottom:1px solid var(--line);padding:0 .45rem .4rem 0}
.scenes p{font-size:.92rem}
a,summary{color:var(--active)}
a{text-decoration-thickness:1px;text-underline-offset:.23em}
summary:focus-visible,a:focus-visible{outline:2px solid var(--active);outline-offset:3px}
td,th{border-bottom:1px solid var(--line);padding:.38rem .5rem;text-align:left;font-size:.91rem}
table{border-collapse:collapse;table-layout:fixed;width:100%}
caption{text-align:left;margin:.4rem 0;color:var(--muted);font-size:.86rem}
th:first-child{padding-left:0;width:28%}
.details{margin-top:1rem;border-block:1px solid var(--line)}
summary{cursor:pointer;padding:.65rem .1rem;font-size:.94rem;font-weight:650}
.details p{padding:0 .1rem .65rem}
pre{white-space:pre-wrap;overflow-wrap:anywhere;font:13px/1.55 ui-monospace,monospace;background:#f2f5f4;padding:.55rem .68rem}
footer{margin-top:.8rem}
@media(max-width:610px){body{font-size:15px}main{margin:0;padding-top:.85rem}.band,.scenes{grid-template-columns:1fr}.card{padding:.6rem .72rem}h1{margin-top:1rem}.sheet{margin-top:.85rem}td,th{padding-inline:.24rem;font-size:.85rem}}
@media print{@page{size:A4;margin:12mm}body{font-size:10pt;background:#fff}main{margin:0;padding:.5rem 0}.card{print-color-adjust:exact;-webkit-print-color-adjust:exact}section,table{break-inside:avoid}}
"""


def make_page(mark):
    h=escape
    by_stage=[]
    split_label={"dev":"开发","holdout":"留出","final":"复验"}
    for s in SPLITS:
        stage=mark["stages"][s]
        by_stage.append(f'<tr><th scope="row">{split_label[s]}</th>'
                        f'<td>+{stage["identity"]}</td><td>+{stage["source-order"]}</td>'
                        '<td>0</td></tr>')
    return f"""<!doctype html><html lang="zh-Hans"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none';style-src 'unsafe-inline';base-uri 'none';form-action 'none'">
<title>Darwin · 试验、复验与恢复</title><style>{CSS}</style></head><body><main>
<header><b>Project Darwin</b><span>offline-workflow-lab · 合成演示</span></header>
<h1>先验证改动，再决定采用</h1>
<p>冻结了两个领域的六组练习、基线和候选说明。现场实际运行了两类确定性转换；没有调用模型。</p>
<section class="band" aria-label="两条实验轨道">
<article class="card"><h2>固定映射：三阶段通过</h2><p>开发组选中<strong>按声明映射</strong>；留出、复验重复通过。结论只针对这六个已知合成练习。</p></article>
<article class="card wait"><h2>模型对照：未运行</h2><p>真实记录为 0，保留原基线 <b>keep</b>，没有生成升级提案。</p></article>
</section>
<section class="sheet"><h2>两种原件，同一检查原则</h2>
<div class="scenes">
<article><h3>教务 CSV</h3><p>编号前导零、日期原文、空备注与一个空格保持。按接收方要求重排列；未映射字段保留。</p>
<p><a href="development/case-csv-dev/as-declared/output.csv">查看 CSV 开发结果</a></p></article>
<article><h3>公共通知 JSONL</h3><p>按明确映射改键名，不猜日期，不改公告正文。JSON 对象键的先后不计分，记录先后仍计分。</p>
<p><a href="development/case-jsonl-dev/as-declared/output.jsonl">查看 JSONL 开发结果</a></p></article>
</div></section>
<section class="sheet"><h2>为什么选中这份确定性候选</h2>
<table><caption>这是每阶段净通过任务数，不是百分比或模型分数。</caption>
<thead><tr><th scope="col">阶段</th><th scope="col">相比不改</th><th scope="col">相比按源顺序映射</th><th scope="col">新增失败</th></tr></thead>
<tbody>{"".join(by_stage)}</tbody></table>
<p class="tag">每阶段有一个 CSV 练习和一个 JSONL 练习。JSONL 的键顺序不是额外收益。不代表优于成熟工作流。</p>
</section>
<details class="details"><summary>核对预算、为何不导出升级、原件如何恢复</summary>
<p>确定性预算按一次有记录的任务与策略组合计；按开发、开发复算、留出和复验四段计，共 {h(str(mark["deterministic_evaluations"]))} 个组合，预算上限 24。首轮结果不偷换候选。真实模型试次为 0。</p>
<p>无观测评审返回 <code>NOT_RUN</code>。继续尝试导出升级，真实命令明确拒绝，未创建提案目录。原基线另存为独立副本，逐字节一致，不覆盖原件，也不会启用或发布。</p>
<p><a href="qualification/qualification.json">确定性验证报告</a> · <a href="model-review/report.json">未运行的模型评审</a> · <a href="baseline-copy/artifact.bin">已核原基线副本</a></p></details>
<footer><span>没有真实名册或公告 · 没有发布</span><span>仅使用本地 Python</span></footer>
</main></body></html>
"""


def run(root):
    check(LAB.is_dir() and not LAB.is_symlink() and (LAB/"optimizer.py").is_file(),"use the matching source checkout")
    root.mkdir(mode=0o700)
    plan,input_dir=make_plan(root)
    frozen=root/"frozen"
    d=invoke("freeze",plan,input_dir,FIX/"arms",LAB/"optimizer.py",frozen,
             "--csv-map",FIX/"csv-map.json","--jsonl-map",FIX/"jsonl-map.json","--policy",FIX/"policy.json")
    frozen_sha=d["frozen_sha256"]
    check(digest(frozen/"manifest.json")==frozen_sha,"freeze receipt did not match")
    development=root/"development"
    first=invoke("suite",frozen,FIX/"csv-map.json",FIX/"jsonl-map.json",FIX/"policy.json",development)
    check(first["selected"] is None and first["provenance"]=="DETERMINISTIC_ONLY"
          and first["split"]=="dev" and first["planned"]==6,"development crossed the wrong evaluation boundary")
    stats={(r["scene"],r["strategy"]):r["status"] for r in first["cases"]}
    check(set(stats)=={(a,b) for a in SCENES for b in STRATEGIES}
          and [stats["csv",s] for s in STRATEGIES]==["MATCH","MISMATCH","MISMATCH"]
          and [stats["jsonl",s] for s in STRATEGIES]==["MATCH","MATCH","MISMATCH"],
          "the two real development scenes did not reproduce")
    for scene in SCENES:
        sample=development/("case-"+scene+"-dev")/"as-declared"/("output."+scene)
        check(sample.read_bytes()==(FIX/scene/"dev.expected").read_bytes(),"separate expected output differs")
    qpath=root/"qualification"
    qualified=invoke("qualify",frozen,development,qpath)
    check(qualified["status"]=="CONFIRMED_DETERMINISTIC" and qualified["provenance"]=="DETERMINISTIC_ONLY",
          "frozen candidate did not reproduce the teaching confirmation")
    check(qualified["selected"]=="as-declared" and qualified["proposed"]=="as-declared","unexpected candidate")
    stages = {}
    for split in SPLITS:
        report=qualified[split]
        check(report["passes"] and not any(x["new_failures"] for x in report["comparisons"].values()),
              "unexpected scenario failure")
        stages[split]={x:j["net_gain"] for x,j in report["comparisons"].items()}
        check(stages[split]=={"source-order":1,"identity":2},"confirmed array moved")
    decdir=root/"model-review"
    assessment=invoke("assess",frozen,decdir)
    review=json.loads((decdir/"report.json").read_bytes())
    check(assessment==review["decision"] and assessment["status"]=="NOT_RUN"
          and assessment["evaluations"]==0 and assessment["selected"]=="keep"
          and assessment["proposed"] is None and review["provenance"]=="NO_OBSERVATIONS",
          "missing model rounds cannot authorize adoption")
    check(json.loads((decdir/"observations.json").read_bytes())==[],"unexpected model receipts")
    invoke("select",frozen,decdir,FIX/"arms"/"typed-tool.bin",root/"should-not-exist",code=2)
    check(not (root/"should-not-exist").exists(),"selection exported an unsupported proposal")
    copy=root/"baseline-copy"
    saved=invoke("restore",frozen,copy)
    check(saved["status"]=="RESTORED_COPY" and (copy/"artifact.bin").read_bytes()
          ==(frozen/"arm-keep.bin").read_bytes()==(FIX/"arms"/"keep.bin").read_bytes(),
          "baseline bytes were not restored")
    check(digest(frozen/"manifest.json")==frozen_sha,"frozen source was changed")
    # Candidate count is derived from the observed suite reports. Replaying six
    # development candidates is a separate stage in the authoring contract.
    counts=[json.loads((qpath/s/"suite.json").read_bytes())["planned"] for s in ("holdout","final")]
    check(counts==[6,6],"the protected teaching groups did not each evaluate six candidates")
    check(qualified["dev_report_sha256"]==digest(development/"suite.json"),"qualifier used a different development receipt")
    calls=2*first["planned"]+sum(counts)
    check(calls==24,"unexpected deterministic evaluation count")
    proof={"schema":"darwin.teaching-demo.v1","frozen_sha256":frozen_sha,"stages":stages,
           "deterministic":qualified["status"],"deterministic_evaluations":calls,"model":assessment["status"],
           "model_evaluations":0,"selection_exported":False,"restored":digest(copy/"artifact.bin"),
           "restored_matches_original":True}
    save(root/"demo-summary.json",proof)
    page=root/"00-start.html"
    put(page,make_page(proof).encode("utf-8"))
    print("Demo complete. Open 00-start.html in the new directory.")
    print(json.dumps({"summary":digest(root/"demo-summary.json"),"html":digest(page)},sort_keys=True))


def main():
    ap=ArgumentParser(description=__doc__)
    ap.add_argument("directory",type=Path,help="new local directory, do not overwrite")
    args=ap.parse_args()
    try:
        check(not args.directory.is_symlink(),"use a new ordinary directory")
        run(args.directory.resolve())
    except (OSError,ValueError,KeyError,ArithmeticError,subprocess.TimeoutExpired) as e:
        msg=str(e) if type(e) is ValueError else type(e).__name__
        ap.exit(2,"Demo stopped without replacing prior output: "+msg+"\n")


if __name__=="__main__":
    main()
