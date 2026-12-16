# Original synthetic fixtures

CSV: fictional enrollment exports. JSONL: invented public notices. Each scene has dev, holdout and final teaching inputs with manually specified expectations. The labels demonstrate the workflow, not an independent blind evaluation. Every group is visible in this source tree before running the demo.

The inputs use one explicit mapping per data format. Column/key order, repeated identifiers, literal dates or date-like strings, empty/space-only text, line breaks, and unselected fields vary. The expected files describe the specified result, not scores or traces from an external model. The arm files illustrate proposed changes and a manually written control. None is executed as code or described as a completed model run.

Do not replace these examples with your own records in a repository. Work on real inputs only in a private non-shared working directory.
