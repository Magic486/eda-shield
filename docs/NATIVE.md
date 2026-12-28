# 在嘉立创 EDA 专业版重放两次改版

2026 年 12 月 28 日，Windows，Python 3.12.7，嘉立创 EDA 专业版 4.1.128.eafc08c8，半离线工程模式。

以下均为公开工程的软件实验。演练脚本只会自动批准文件哈希完全相符的指定样例和指定操作。它们使用预设提案，没有连接云端模型。两份数据均来自上游的固定版本，原始工程未收入本仓库。请尊重各上游许可。

## 准备

安装[嘉立创 EDA 专业版](https://lceda.cn/page/download)。运行 `lceda-pro doctor` 和 `lceda-pro mode query`。本工具不会替你切换模式。专业版本身及官方库换型在半离线模式下可能联网。请先保存并关闭原工程。建议先在隔离的公开练习目录运行。

```powershell
python -m examples.fetch envmon local-envmon
python -m examples.fetch ch340 local-ch340
python -m examples.real_pair local-envmon result-pair
python -m examples.real_ch340 local-ch340 result-ch340
```

命令均以仓库根目录为起点。每次使用全新目录。一个例子需要几分钟，等待专业版冷启动、落盘和重开。在使用网络下载样例前可先检查 [sources.json](../examples/sources.json)。脚本只从 GitHub 获取列出的工程数据，并核对每个文件的 SHA-256。网络不通时，从下面的固定版本链接按原相对路径手工复制这五个文件。保留原始行尾。不要将其他文件放在同一目录。

## 实验一　相同提案和一个隐藏端点

输入为 [EnvMon-v3](https://github.com/WXFffff666/envmon/tree/ccb7ccaa8c1e30a428f1ec6712163128324ae328/eda/EnvMon-v3) 的 SCH-EnvMon / P1。测试者预先保护 J4 的 2 号脚和 EN 网络。公开投影只含六颗候选电阻及其局部关系。换型模板 R9 的物料信息留在本机。

- A 为原始公开设计。B 是临时生成的故障注入样例。只在固定版本副本上，把 J4.2 导线的 NET 属性由 GPIO0 换成 I2C_SCL，再交给专业版读取。它模拟同一设计在客户接插件上的不同连接，不能当成上游工程存在缺陷的证据。
- 比较两个真实网表导出的全部器件与引脚。在 156 条引脚记录中，仅 J4.2 一条不同。测试脚本为本次离线对照共享同一个临时标识，断言两个局部视图逐字节一致。正常独立任务每次均产生新标识。
- 重放同一份建议，选择 D3、D4，映射到本机 R3、R4。A 按 R9 的官方库型号替换，B 因 R4 与受保护端点相连，整批拒绝。即使把 A 的确认码交给 B 也不交付文件。测试阻值仅用于验证变更行为。

| 核对项 | A | B |
|---|---|---|
| 预计动作 | 替换两颗电阻 | 整批停止 |
| 观察结果 | 4.7 kΩ / C23162 → 10 kΩ / C25804 | PROTECTED，无输出目录 |
| Source、网表、BOM | 关闭重开，核对 30 个器件、156 条引脚记录及 30 个物料归属 | 写入前停止 |
| 原始文件 | 清单及字节校验一致 | 清单及字节校验一致 |

本机完整一轮耗时 186.8 秒。见 [压缩结果](paired-run.json) 与 [复现实验](../examples/real_pair.py)。首次整套演练在重开检查通过后，Windows 拒绝移动刚才由 EDA 打开的目录。首次没有交付副本。改为逐文件复制已核验清单、核对新目录哈希，再发布整个目录。表中为修复后从头复跑的观察。

## 实验二　位号与物料分组

输入为 [EasyBoard 的 CH340-3V3-Mini](https://github.com/gjjjjjjjjjy/easyboard/tree/6221e1259ba8598bc1a2f08e512027e21e41c1b8/examples/ch340-3v3-mini/eda-project)，Schematic1 / P1。只将 R1 改为 R101。R2 与 R1 属于同一行物料，重开后行内排序会发生变化。按位号拆分合并行，核对 10 个器件、54 条引脚记录及 10 个物料归属，C25905 保持不变。再次打开已使用的授权任务得到 CLOSED。全程约 143.3 秒。[实测摘要](ch340-run.json) · [复现实验](../examples/real_ch340.py)

两个成功案例的单页格式检查均为 0 错误、1 警告、1 提示。AHT20 节点含两个图页，首版报 MULTIPAGE。USB Hub 有 32 个原始格式错误，首版报 FORMAT。两个输入均未作为写回成功计数，见[立项前 CLI 练习](CLI-PREFLIGHT.md)。

## 如何复核

1. 记录工程内每个文件的内容哈希。在临时目录创建副本，只在副本上启动独立的专业版无界面会话。检查图页身份、规模、位号和格式诊断。
2. 从 [Source](https://prodocs.lceda.cn/cn/api/reference/pro-api.sch_sourceprimitivecomponent.html)、JLCEDA 网表、制表符分隔的物料表获取三份读数。按图元 ID、位号、Unique ID 与引脚号对应。空网络保留为空，不把两个空名当成相连。目标电阻两端须能确认。
3. 重新从输入创建执行副本。再次读取三份数据，核对原始版本与审批内容。位号使用 [update](https://prodocs.lceda.cn/cn/api/reference/pro-api.sch_sourceprimitivecomponent.update.html)，换型使用 [replace](https://prodocs.lceda.cn/cn/api/reference/pro-api.sch_sourceprimitivecomponent.replace.html)。库、料号和目标位号仅由本机确定。等待保存和所有文档一致，关闭本次创建的会话。
4. 在新会话中重开。对照从基线推导的预期源对象、网表和逐器件 BOM。忽略临时工程 ID、物料行序号和组内排序，保留原设计规则、完整引脚记录、无关属性及非目标器件。已选模板只允许替换限定的物料属性。检查 PCB 等附属文件未变。
5. 在 `result-pair/A/project` 或 `result-ch340/verified/project` 查看通过核对的副本。旁边的 `report.private.json` 包含本地改动计划、检查和指纹。不要将本机工作目录或报告传给模型。

**边界**　只处理独立的单页文件夹工程。只接受可完整映射到网表及 BOM 的元件，最多 256 个。仅已验证的电阻位号与已有同封装物料模板换型可原生写回。两端引脚、封装相同、表面型号一致仍不能证明电气合规。检查覆盖可见的 Source、网表、BOM 和附属文件，未覆盖原理图所有绘图信息。PCB 保持原版，不会同步改版，请勿直接送厂。
