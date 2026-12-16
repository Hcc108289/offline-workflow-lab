# Darwin Lab 0.1.0rc1 engineer handoff
Python 3.12 and 3.13 were tested. Standard library; run from clean checkout with python -B -m darwin_lab. No package installation needed. Verify python -B -m unittest discover -s tests -v. The exact release-source digests are in SHA256.json. No prior candidate, source records or QA logs are included.

## CLI
    python -B -m darwin_lab freeze PLAN INPUT_DIR ARTIFACT_DIR SCORING_FILE NEW_DIR --csv-map CSV_MAP --jsonl-map JSONL_MAP --policy POLICY
    python -B -m darwin_lab reserve FROZEN TASK_ID ARM_ID
    python -B -m darwin_lab candidates FROZEN DEV_TASK_ID MAP POLICY NEW_DIR
    python -B -m darwin_lab suite FROZEN CSV_MAP JSONL_MAP POLICY NEW_DIR
    python -B -m darwin_lab qualify FROZEN DEV_SUITE NEW_DIR
    python -B -m darwin_lab assess FROZEN NEW_DIR [--observations OBSERVATIONS.json]
    python -B -m darwin_lab select FROZEN ASSESSMENT ARTIFACT NEW_DIR
    python -B -m darwin_lab restore FROZEN NEW_DIR
    python -B -m darwin_lab csv run INPUT.csv MAP.json NEW_DIR

Freeze binds declared per-task input bytes (TASK_ID.input), expected output inline in the plan, scoring bytes, declared arm artifact bytes (ARM_ID.bin), and optional all-or-none CSV map, JSONL map, strategy policy. Config omitted only for development practice and model-record evaluation; protected deterministic qualification requires all three preregistered files and exact bytes. Oracle answers are private. Own trusted local directories only; local SHA seals are integrity checks, not an attestation or signature.

CSV adaptation is the unchanged calibrated r2 implementation. JSONL adaptation requires UTF-8, one object per line; duplicate keys, missing mapped keys, collisions, nonfinite numbers and ill-formed input are rejected. Mapped keys first; extras kept in each object's source order; nested structure and scalar values intact, including original numeric tokens. Output LF, no BOM. Both scenes are dispatched by the same deterministic runtime. Composition/qualification uses the same typed oracle as imported model evaluation, not the adapter's own expected-output generator.

Development CLI never executes or scores protected cases; local integrity checks still read their frozen input bytes. Qualification independently regenerates development result (included in budget) and compares the entire canonical summary; holds out only after as-declared beats both built-in controls with no new failures. Holdout must pass before final runs. Reproducibility is not superiority against an external mature competitor. CONFIRMED_DETERMINISTIC never changes active version. reserve is an optional local atomic attempt-slot ledger only, cannot govern an external executor; assess validates imported claimed usage and says NOT_RUN when absent. Receipts copy private input/output/observations; do not upload them. select requires explicit request, replayable ADOPT and matching artifact hash, exports a candidate proposal only. restore exports the byte-identical baseline into a new folder, never modifies deployment.

Author test uses entirely synthetic fixtures on both languages/three stages, verifies NOT_RUN/no promotion, confirmation, tie bypass, rollback after holdout (final untouched), changed configuration refusal, no-prereg qualification refusal, dev tamper detection even with rewritten seal, budget refusal before writing, safe restoration, and incomplete-evidence refusal. No real model execution, no output to external systems, no Windows or macOS hardware test.
