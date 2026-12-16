# 如何补上真实模型验证（目前未运行）

离线软件可冻结实验、实际运行两个确定性转换、限定工作量、复算决定、拒绝证据不足的升级、另存原配置。没有可用且经授权的同模型同预算运行接口，也没有进行收费调用，**真实模型、跨模型效果目前都是 NOT RUN**。不能用聊天回复、教学样例、纯转换结果或手填数据冒充真实观测。

## 一条可真正接入的记录

合法观测文件是 JSON 数组，一项对应一次真实执行。下面是结构，不是观测数据；大写值需要从实际冻结计划和实际运行获得，不能照抄：

```text
{
  "task": TASK_ID, "arm": ARM_ID,
  "model": ACTUAL_PINNED_MODEL_VERSION, "config": CONFIG_SHA256,
  "artifact_sha256": ARM_BYTES_SHA256,
  "input_sha256": INPUT_BYTES_SHA256,
  "scoring_sha256": FROZEN_SCORER_SHA256,
  "usage": {"calls": MEASURED_CALLS, "context_tokens": MEASURED_CONTEXT_TOKENS,
            "output_tokens": MEASURED_OUTPUT_TOKENS, "tool_calls": MEASURED_TOOL_CALLS},
  "output": ACTUAL_OUTPUT_TEXT_OR_NULL
}
```

真失败可记实际资源和 null；未运行不造记录。运行账在外部参与者手中，摘要只绑定内容，不能证明提供者和次数。与对应的原输出、模型版本、有效配置和资源账独立核对。

## 最短可检验路径

1. 在离线私有目录冻结两领域各若干独立新例，按开发、留出、最终拆分；冻结原方案、无 Skill、专家精简版、优化候选与一项成熟强对照的具体文件和条件。只向模型提供当次待处理数据和当次获准的策略，不能给答案或整个冻结目录。
2. 若后续获准连接一个已具相同模型和实际预算控制的宿主，先做一条**非正式烟测**检验计数和记录格式，再按同一固定模型、工具权限、资源上限、任务数据运行开发；保留真实失败与资源账。只有一名候选过开发门才继续，留出失败不运行最终。在每域每阶段只有一条、五臂、一个强对照的最小矩阵中，开发 10 次，过门后尚需 12 次保护评估；这个规模只够查流程，不足以证明普遍收益。
3. 外部执行前可选用 `python -B -m darwin_lab reserve FROZEN TASK_ID ARM_ID` 登记一次意图；它不是计费或速率限制，不可替代宿主控制。收集真实记录后，运行 `python -B -m darwin_lab assess FROZEN REVIEW_DIR --observations ACTUAL_RECORDS.json`。不提供 records 时显式 NOT_RUN。看新失败、跨域子组、相同资源档，以及是否胜过强对照；持平不能宣称提升。
4. **跨模型**另起一次同口径的阶段冻结，用第二个明确版本分别比较自己的各臂；不可把不同模型的输出混入一份 plan。真实材质和评测原件都在所有待公开的仓库之外。模型运行权限、可靠计量或独立任务还不具备时，保留未验证，不补收费执行。
