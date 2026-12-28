# 复核一次 Codex 与 EDA Shield 的同题实验

只使用已固定版本的公开原理图。以下各命令在仓库根目录运行，Python 3.11 或更新版本，保留断言。无需安装 Python 第三方依赖。默认复核、做报告和导出表格都不连接模型。

## 先看已有记录

```powershell
python -m examples.paired_replay
python -m examples.transfer_replay
python -m examples.paired_report local-report.html
python -m examples.paired_csv local-results.csv
```

导出文件名须是新路径。HTML 数据内嵌，可以离线打开。CSV 含全部 66 行主试验判分，另列服务补测、用途复测和单项信息补测。五条复用行的 Token 和时长留空。物料表列按器件数统计，不按分组行数。首次写回与复测的秒数、重开后核对的器件和快照摘要分别列出。

| 证据 | 可以核对什么 |
|---|---|
| [protocol.json](paired/protocol.json) | 五个源版本、模型、推理档、请求顺序、61 份提示摘要及各类字段数量 |
| [answers.json](paired/answers.json) | 原始答复文本、启动时间、Token、首轮及重试时间、传输失败归类。未保存账户凭据或模型内部推理 |
| [observations.json](paired/observations.json) | 66 行独立判分、字段计数、错选与保护、原生回执、预设正对照、引脚变体 |
| [followup.json](paired/followup.json) | 同数量错选的穷举、同板特征唯一性、连接条件复核、服务补测、用途复测与[单项信息补测](PAIRED-ABLATION.md) |
| [transfer.json](paired/transfer.json) | 新候选工程独立筛选，见[范围检查](TRANSFER-RESULTS.md) |
| [original-engine.json](paired/original-engine.json) | 将原版复核引擎与当前判分器隔离运行后得到的选择、故障和逐题结果摘要，与当前版本主试验逐一对照 |

默认程序检查清单、题号、回复关联、计数和回执内部一致性。它不会重新向供应商请求历史回答，也不能独立证明服务出处。模型答复的截取和计时由本机实验脚本记录。已有证据中没有私人设计，也没有将上游原理图重新分发。

## 重新取得五份工程，核对题面和判分

需要本机安装嘉立创 EDA 专业版及其 CLI。参阅[原生演练](NATIVE.md)。下载脚本只读取[固定来源](../examples/sources.json)中的工程文件，逐个核对 SHA-256。请尊重上游许可。下列命令在全新的本机目录工作。

```powershell
New-Item -ItemType Directory -Path local-inputs
python -m examples.fetch envmon local-inputs/envmon
python -m examples.fetch ch340 local-inputs/ch340
python -m examples.fetch rx local-inputs/rx
python -m examples.fetch pad local-inputs/pad
python -m examples.fetch hub local-inputs/hub
python -m examples.paired_replay --sources local-inputs
python -m examples.paired_inputs local-inputs local-prompts --include-followup
```

带 `--sources` 时会在临时副本打开专业版并核对所有 61 条输入摘要，再用现有回复重算代号映射、选择集合、保护复核、错选组合和补测。最后一条命令独立重建 61 份原提示、5 份精细用途提示和 6 份单项信息提示。它包含整板输入，仅供已公开的固定工程使用。5 个 X 场景直接复用同板 W 的 Shield 提示与回答。原始数据保存在本机的目标目录，脚本不会将这些提示发给模型。

## 重放一次真实模型答复和两次同值错选

```powershell
python -m examples.paired_boundary local-inputs
```

[拒绝演练](../examples/paired_boundary.py)需要上一步的 EnvMon 和触控板两个子目录。它从记录中取出 EW 的真实 Codex 回答，在临时副本上改一处隐藏连线，使用专业版重新读取。对照原始板和变体的全部器件与引脚，验证输入相同、实际拒绝原因和旧审批失效。然后向触控板提供两种人工构造的同值错选。每条负例都先核对拒绝原因，才检查交付入口是否同样拒绝。全程不调用模型，不批准任何错选，也不留下改版副本。

## 真实重开一个已经答对的任务

先使用只读模式查看批准内容。第二条会为这份固定公开演练在新目录创建一个经过核验的工程副本，需等待三次专业版读写会话。流程要求题面、工程、选择对象、操作和目标逐项吻合。拒绝原始回复中的错选、暂停、空答或未核定的改动。

```powershell
python -m examples.paired_write local-inputs EW-shield
python -m examples.paired_write local-inputs EW-shield --write-copy local-envmon-check
```

可将 `EW-shield` 更换为主试验写题中有正确回复的编号。服务补测、标签复测和单项信息补测分别用 `--phase secondary`、`--phase refined` 和 `--phase ablation`。只有明确指定 `--write-copy` 时才会实际写入。重开后逐一检查计划中的修改、其余源对象、物料、网络和原文件清单。软件会拒绝已有的输出目录。副本只包含原理图改版，PCB 文件保持原样。不得按这些演练副本直接下单。

## 如何复做同一模型输入

本次执行用 Codex CLI 0.154.0、gpt-6-astra、medium 及已有 ChatGPT 登录。每个请求在单独的空临时目录执行。未使用本项目可选的 Responses API。原测试的 CLI 选项如下，最后的短横线表示以 UTF-8 从标准输入读取一份提示。实际启动时另用 `-C` 指明该空目录。

```text
codex exec --ignore-user-config --skip-git-repo-check --ephemeral --json --color never
  -m gpt-6-astra -c model_reasoning_effort="medium" -c web_search="disabled"
  -c forced_login_method="chatgpt" -c project_doc_max_bytes=0 -s read-only
  --disable multi_agent --disable apps --disable hooks --disable memories
  --disable plugins --disable unified_exec --disable shell_tool -
```

如需另做在线实验，只向自己的授权服务提交允许外发的公开题面。运行会使用账户额度，版本与可用模型可能变化。请保留新实验原始结果，不要覆盖仓库记录。固定题序使用种子 20261228，模型生成本身没有固定随机种子。按条记录最后一条模型消息以及完成事件给出的 Token。初试按[主方案](PAIRED-PROTOCOL.md)保留失败。服务返回 429 后改为串行退避，调用间等待不计入单条推理耗时。另见[补测方案](PAIRED-FOLLOWUP.md)。

用真实项目重跑时，只能把不含本机全工程授权的受控文本通道视为这里测过的边界。让模型自行操作开发机或读取已有完整项目的会话会改变比较条件。
