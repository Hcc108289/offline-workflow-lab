# Offline Workflow Lab

Project Darwin is an offline lab for checking proposed changes to a workflow. Freeze the baseline, candidate artifacts, inputs, reference outputs, scoring identity and budgets before running comparisons. Review separately recorded evidence before exporting a proposal. The lab does not install or deploy an artifact for you.

[中文快速开始](QUICKSTART.zh-CN.md) · [Release notes](RELEASE_NOTES.md) · [MIT License](LICENSE)

## Try it locally

From the source checkout with Python 3.12 or 3.13:

```sh
python -B examples/demo.py DARWIN_DEMO
```

Open **DARWIN_DEMO/00-start.html**. The command creates a new directory and will not overwrite one. No installation, network, API key or model is needed. The source checkout should contain only the bundled teaching data; use a separate private location for real evaluations.

The demo freezes an enrollment CSV and a public-notice JSONL exercise in each of three groups. It runs the fixed mapping candidates, checks the declared mapping against fixed in-lab controls, reproduces the original artifact byte for byte, and confirms that a model proposal cannot be exported without qualifying evidence.

These are two separate tracks in the report:

- **Deterministic candidate check.** This run really transforms both formats. It distinguishes text values and preserves row order. CSV columns follow the declared order; JSON object member order is not an extra scoring benefit. In the teaching cases the declared mapping passes development, holdout and final checks against the two built-in controls.
- **Model assessment.** The demo submits no observations. It returns **NOT_RUN**, keeps the baseline and refuses to export a model proposal. The included arms are illustrative local artifacts, not model outputs. The teaching groups are visible in the repository; they are not independent blind test sets.

## How the workflow fits together

1. **Freeze.** Choose actual model/configuration identifiers for your experiment, a baseline and proposed artifacts, independently prepared inputs/expected outputs, and limits. The scorer is built in: it compares CSV cells in order and JSONL objects in record order; the supplied scorer file binds an identity but does not register a new scoring algorithm. Keep development, holdout and final data separate across both scenes. Provide the mapping and policy at freeze time for deterministic qualification; do not change rules after seeing scores.
2. **Run and record.** Run built-in deterministic candidates through the local CLI. If you have a separately authorized model host, run the model evaluations there under the same pinned model, configuration, budget and per-task input across arms. Retain actual artifacts and meters. Keep failures; never fill a missing attempt with a guessed outcome. Do not give a model the plan's expected answers or the whole frozen directory.
3. **Review.** Keep the candidate fixed while taking it from development to holdout and final. A gain on development alone is insufficient. Compare against the unchanged baseline and predeclared controls; a new failure can block adoption. Deterministic qualification and imported model assessment are separate decisions.
4. **Export or return to baseline.** The model proposal is a separately exported byte copy, only after a reproducible affirmative assessment and matching artifact digest. Restoring the baseline also makes a new copy. Neither command changes an installed Skill, an existing file or a deployment.

## Local commands

Run `python -B -m darwin_lab --help` from the source directory for command syntax. For real data, make a private, non-shared local directory outside every Git checkout and change into it **before putting real files there**. Use your trusted source path to import the CLI from that directory. For example, after setting an appropriate absolute repository path:

- Bash: `export PYTHONPATH="/absolute/path/to/offline-workflow-lab"`
- PowerShell: `$env:PYTHONPATH = 'C:\path\to\offline-workflow-lab'`

The CLI commands below are relative to the private directory, not the checkout. Prepare the plan, task input files and arm artifacts first. Use the demo's generated plan as a shape example only; do not reuse the illustrative model identifier, limits or expected answers in a real assessment.

```sh
python -B -m darwin_lab freeze plan.json inputs arms scoring.py frozen --csv-map csv-map.json --jsonl-map jsonl-map.json --policy policy.json
python -B -m darwin_lab suite frozen csv-map.json jsonl-map.json policy.json development
python -B -m darwin_lab qualify frozen development qualification
python -B -m darwin_lab assess frozen model-review --observations observations.json
python -B -m darwin_lab restore frozen baseline-copy
```

Each frozen input is an explicit file named `<task_id>.input`. Each arm is an inert artifact named `<arm_id>.bin` that matches its declared SHA-256. Observations are submitted as a JSON array with the task, arm, actual model and configuration, artifact/input/scorer digests, usage and output. A failed execution can have a null output; an unrun task has no record. If you do not have observations, omit `--observations`; the assessment should then be `NOT_RUN`.

Use `reserve FROZEN TASK ARM` to record an intended local attempt before using an external host. This optional ledger does not invoke a model or enforce payment, calls or retry behavior outside the lab. Assessment checks the supplied record and limits; it cannot prove where a record came from or that a reservation and external call match.

Keep frozen inputs, output receipts, reports and any external raw logs local. A frozen copy can include original data, rule artifacts and expected answers. It is not a redaction or a signature. Do not put it in a source tree, rely on `.gitignore` for privacy, or publish it with this candidate.

## Run the workflow tests

From the source checkout:

```sh
python -B -m unittest discover -s tests -v
```

## What the evidence supports

This is a local tool, not a guarantee that a change improves a model, saves human time or beats an established configured workflow. The public demo is synthetic. Do not cite deterministic transformations, a pass in a teaching set, an empty assessment, or a successful replay as model results. A real evaluation needs separately authorized, comparable model runs and independent tasks.

This prerelease distributes source, instructions and original synthetic fixtures under the MIT License; it is not on a package registry. Linux checks use CPython 3.12 and 3.13; Windows and phones have not been tested on physical devices.
