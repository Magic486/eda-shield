# 一次任务只分享必要的信息

## 哪些数据可以交给模型

操作人掌握完整工程、授权文件和工作区。模型唯一需要的是核对过的 `preview.json`，或由其构成的完整请求正文。模型不能获得工程目录、本地工具、命令执行或以前的整板对话。请使用独立的会话和受控的文本通道。一个已经能够打开你的整个工程的助手也可以绕开这个流程。

任务标识是随机生成的临时值。D1、D2 只代表本次清单的器件顺序，L1、L2 只代表投影内的连通关系。不会直接带出原始位号、网名、工程路径、采购料号、内部映射或未选中的端点。局部拓扑、用途、数量和阻值仍可能揭示设计意图。使用前请自行判断客户是否允许披露这些信息。

## 读取与授权

使用公开 EnvMon 演练，先按[样例说明](NATIVE.md)准备 `local-envmon`。在 PowerShell 中运行以下命令。其他终端可直接使用相同的 Python 命令。

```powershell
python -m eda_shield inspect local-envmon
python -m eda_shield prepare local-envmon examples/envmon.json local-task
python -m eda_shield preview local-task
```

第一次命令列出本地真实网络，仅供工程师查看。第二次创建工作区及预览，第三次仅重看。每次准备需要单独的新目录。工作区内的 `session.private.json` 包含敏感本地资料，不应分享或提交。任何本机程序若能读取你的用户文件，也可能读到这些资料。

以 [envmon.json](../examples/envmon.json) 为例，R1、R2、R3、R4、R7、R8 可见。只授予 R3 与 R4 换型权，R9 作为本地模板。J4.2 以及 EN 网络上的元件禁止修改。模板仅用于读取物料，R9 本身不会被改动。请根据真实任务单独定义这些字段。

| 配置 | 含义 |
|---|---|
| task | job 可选 sensor_pullups、usb_series、cc_pulldowns、enable_pullup、selected。指定一种操作、准确数量和唯一目标 |
| visible | 本次可见的电阻，列表顺序决定代号 |
| fields | value 为阻值，links 为局部连接，roles 为人工标注的角色。授权角色须同时可见连接 |
| roles | 本机将已知网络映射到受限的角色字典。角色名见 [domain.py](../eda_shield/domain.py) |
| required_roles | 可选的本机限制。给每个目标指定一个不同的信号用途。该列表不进入模型预览，是否分享用途仍由 fields 决定 |
| required_values | 可选的本机限制。原阻值需逐个匹配，允许重复，顺序不限，文本格式要和原理图一致 |
| chain_ends | 可选的本机限制。两颗电阻必须共享一个中点，另两端分别连到指定的两个本机网名。顺序不限 |
| grants | 本机逐个授权。replace 以已存在且同封装的电阻为物料模板。renumber 使用本机预先分配的新位号 |
| protect_nets / protect_pins | 直接锁定网络，或锁定与特定引脚相连的网络。解析不到就停止 |

例如要给电池采样分压器改位号，可以在本机授权文件的顶层加入 `"required_values": ["1MΩ", "1MΩ"]` 和 `"chain_ends": ["BAT", "GND"]`。前者能排除阻值不对的支路，后者再排除两个阻值都对但接错网络的组合。两个名称必须是当前原理图中核对过的真实网名。这些条件不改变分享给模型的字段，改动后需要重新审批。它们只检查所写的条件。如果相同两端间还有别的分压支路，仍需人工辨别。中点上允许存在其他负载，工具不判断电压是否合适。

`identify` 仅给出候选，target 为 `match`。改位号时 target 为 `assigned`。换型时 target 为目标阻值，精确匹配。纯属性 `set_value` 只用于离线审核，对已绑定的物料会拒绝。原生执行只支持改位号及换型。带采购绑定时禁止只更新显示阻值。

## 两颗电阻都能改，但今天只允许改一条信号

在 [CH340 的通道样例](../examples/ch340-specific.json) 里，R1 和 R2 都有改位号的权限，阻值相同。任务只针对通道 1。若仅把两条线都标成 `usb_cc`，模型没有依据辨别通道。

1. 在本机按原理图分别标明 `cc_channel_one` 和 `cc_channel_two`。也可以分别标注 USB 正负数据线 `usb_data_positive`、`usb_data_negative`，或灯色 `indicator_red`、`indicator_green`、`indicator_blue`。这些用途标签会增加外部可推断的信息，分享前请核对预览。
2. 在本机指定 `"required_roles": ["cc_channel_one"]`。本例可见顺序是 R2、R1，应当选 D2。若提交 D1，会因 SIGNAL_MISMATCH 被拒绝。任一用途找不到唯一候选，或多个用途指向同一个候选时，会因 SIGNAL_AMBIGUOUS 停止。
3. 若完全不允许透露用途，移除 fields 中的 roles。本地用途核对仍然有效。模型可能没有足够信息独立选择，此时请在本机人工选取。

这项约束依赖用户正确标注用途及确认目标。标反两条线，程序也会照错标签处理。已有明确位号时，只给对应器件授予权限更直接。默认配置不会自动理解任意中文里的目标信号。

## 离线接收提案

以下均为 JSON 模板。将示意的 ticket 换成当前预览中的字符串。把文件放在工程之外，UTF-8 编码。理由为可选短文本，永远不作为命令执行。

```json
{
  "kind":"edit",
  "ticket":"复制当前预览的 ticket",
  "items":[
    {"id":"D3","op":"replace","old":"4.7kΩ","new":"10kΩ"},
    {"id":"D4","op":"replace","old":"4.7kΩ","new":"10kΩ"}
  ]
}
```

```powershell
python -m eda_shield review local-task proposal.json
python -m eda_shield apply local-task proposal.json --approve <本人核对后复制完整确认码> --out local-result
```

只有 `ready` 的判断才产生本机确认码。先在本机核实位号、目标物料、用途和保护条件，再将第二行的占位符连同尖括号替换掉。执行期间若工程变化、落盘失败或复核不符，本次不交付。进入执行即占用该任务，失败也要重新 prepare。输出目录只包含 `project` 副本和 `report.private.json` 报告。请用嘉立创 EDA 自行复核原理图，禁止直接投产。确认码用于检测内容变化，不能认证操作人身份或阻止恶意本机程序。

需要补充时，预先从配置的 fields 中移除 roles，重新 prepare。模型可返回下列内容。

```json
{"kind":"ask","ticket":"复制本次 ticket","field":"roles","reason":"需要区分两条总线"}
```

先运行 `python -m eda_shield review local-task question.json`。若同意，运行 `python -m eda_shield extend local-task question.json --allow roles --out local-next` 查看累计内容。只允许本次请求的单个字段。旧任务作废，新预览需要重新核对，系统不会自动分享。不同意可执行 `python -m eda_shield cancel local-task`。

## 可选的 OpenAI 文本请求

本项目使用 [Responses API](https://developers.openai.com/api/docs/quickstart) 和[结构化输出](https://developers.openai.com/api/docs/guides/structured-outputs/)。指定 [gpt-5.4-nano-2026-03-17](https://developers.openai.com/api/docs/models/gpt-5.4-nano)，是否可用及收费以你的账户为准。模型只在可见代号中选择、补问或放弃。程序从预览填入原值和目标，仍须本地规则和本人复核。

```powershell
python -m eda_shield request local-task
python -m eda_shield send local-task --approve-send <核对后的正文哈希> --out local-reply.json
python -m eda_shield review local-task local-reply.json
```

第一条展示发送正文和 SHA-256，不联网。第二条可能产生实际费用，只有显式调用才会发送。它只使用为本工具单独配置的环境变量 `EDA_SHIELD_OPENAI_KEY`，直接连接 `https://api.openai.com/v1/responses`。不读取其他程序的 API 密钥或自定义地址，不开放文件或工具，不拼接历史，不自动重试。预览覆盖 HTTP 请求正文。网络元数据及认证头不在预览中。不要把密钥写入项目或命令历史。

`store: false` 不等于零留存，具体见[服务数据控制](https://developers.openai.com/api/docs/guides/your-data/)。无法获准对外发送时，请完整跳过这一节。当前这条路径仅做本地回环请求验证，尚未进行付费在线测试。
