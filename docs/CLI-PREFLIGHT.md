# 立项前的嘉立创 EDA CLI 练习记录

2026 年 12 月 27 日 · Windows · 嘉立创 EDA 专业版 4.1.128.eafc08c8 · 半离线模式

**把阻值改成 4.7 kΩ，采购料号是否会跟着变？** 这次在四份公开工程的临时副本中单独更新 `Value`，重开后都保留了原料号。在其中一份副本上改用器件替换，才同时得到新阻值和新料号。

练习测试的是专业版的两个接口。没有运行授权系统、接入模型、评估电气适用性或制作电路板。修改仅用于观察属性传播，勿把练习参数用于生产。下表中的冲突是我们刻意在临时副本上制造的。

## 一份工程，两种操作

固定输入为 [EasyBoard 中的 AHT20 Node](https://github.com/gjjjjjjjjjy/easyboard/tree/6221e1259ba8598bc1a2f08e512027e21e41c1b8/examples/aht20-node/eda-project)，图页为 `Schematic1/P1`，操作对象为 `R1`。每次从同一原始版本另建临时副本。采集 Source、网表和物料表（BOM），等待写入完成后关闭工程并在新会话中重开。

| 重开后检查 | 原始数据 | 只更新 Value | 替换器件 |
|---|---|---|---|
| 标称阻值 | 10 kΩ | 4.7 kΩ | 4.7 kΩ |
| 采购料号 | C25744 | C25744 | C25900 |
| 制造商型号 | 0402WGF1002TCE | 0402WGF1002TCE | 0402WGF4701TCE |
| R1 所在 BOM 分组 | R1、R2 | R1 | R1、R3、R4 |
| BOM 行数 | 14 | 15 | 14 |
| P1 格式错误数 | 0 | 0 | 0 |

立创商城目录将 [C25744](https://www.lcsc.com/product-detail/Chip-Resistor-Surface-Mount_UNI-ROYAL-0402WGF1002TCE_C25744.html) 标为 10 kΩ，[C25900](https://www.lcsc.com/product-detail/C25900.html) 标为 4.7 kΩ。仅改标称值时，三个导出视图都能一致地记录一个阻值与原物料不匹配的组合。格式校验也无法代替选料核对。

两次测试重开后网表均有 25 个器件。逐项核对 120 条“位号、引脚号、网络名”记录，结果均与基线一致。封装绑定未变。空网名按原记录比较，不将其推断为连通。该样例的 R1 接 BOOT0 和 GND，R3、R4 才在 SCL、SDA 上，测试没有把 R1 当成 I²C 上拉。

## 其他输入与已知问题

| 固定版本 | 目标 | 原值 → 练习值 | 重开后料号 | 核对引脚条数 | P1 格式错误数（修改前后相同） |
|---|---|---|---|---:|---:|
| [RA6E2](https://github.com/easyeda/easyeda-viewer/tree/6afb7258e8e46bd636240e8113a48a883f9488f8/samples/RA6E2-eprj3) | R8 | 10 kΩ → 4.7 kΩ | C60490 | 173 | 20 |
| [USB Hub](https://github.com/xunjra/USB-Hub-2.0/tree/44e628bb3dbfb87b1008a38992e26541d795be2b) | R1 | 5.1 kΩ → 10 kΩ | C23186 | 83 | 32 |
| [官方格式示例](https://github.com/easyeda/easyeda-eprj3-format/tree/211ebee8cb269a7c7b05950e4f9f1d443b293859/example/eprj3-example) | R1 | 4.7 kΩ → 10 kΩ | C2107912 | 24 | 1 |

- 后三个输入在当前版本的单页格式检查中原本就有错误，包括缺少字段和单页无法解析的资源引用。只能用于对照读取行为，不能标为无错误的工程。AHT20 的格式检查也有 1 个警告和 1 条提示。
- USB Hub 中 `get` 对 R2 返回的属性未含阻值与料号，网表和合并 BOM 则含有这些信息。仅凭该次观察无法判定原因，读取不到时不能填入猜测值。
- 这四份工程均为便利抽样，部分含多个图页。测试只在 Schematic1 的 P1 上动了一个对象，表中的引脚数来自导出的网表。不能据此声称已经支持跨页授权或任意器件替换。
- 按照每个输入的固定 Git 版本校验下载的工程数据文件。只复制 EDA 数据，不执行第三方仓库的脚本，未在这里再分发原工程。五个独立操作后，原始输入的文件清单与内容校验保持一致。

## 复核步骤

1. 安装[嘉立创 EDA 专业版](https://lceda.cn/page/download)并使用本地模式。运行 `lceda-pro doctor` 确认连接及版本，`lceda-pro mode query` 确认工作模式。按上方固定版本下载可公开使用的样例，分别复制完整工程数据到空目录。只打开一次性副本。
2. 在副本目录运行 `lceda-pro format validate --file "sch/Schematic1/P1.esch2"`。记录内层 `summary` 和错误代码。在 AHT20 的第一次练习中，预期格式错误为 0。
3. 在 CLI 中打开副本，等候工程及目标图页就绪。用 `sch_SourcePrimitiveComponent.get` 核对目标位号和原属性。AHT20 的 R1 图元标识为 `f332aae7eb71d7c1`，只适用于该固定版本。
4. 在两个全新副本上分别运行[修改器件](https://prodocs.lceda.cn/cn/api/reference/pro-api.sch_sourceprimitivecomponent.update.html)和[替换器件](https://prodocs.lceda.cn/cn/api/reference/pro-api.sch_sourceprimitivecomponent.replace.html)。两次使用相同的目标定位参数。前者的业务属性仅传 `Value`，值取 `4.7kΩ`。后者的名称用 `0402WGF4701TCE`，所属库使用该工程中 R3 对应的官方器件库。检查每层业务返回值。库不可用应保留失败结果。
5. 依次等待 [waitForPersistReady 与 waitForAllDocsConsistent](https://prodocs.lceda.cn/cn/api/reference/pro-api.sch_sourceprimitivecomponent.html)，关闭本次创建的会话。另起会话从磁盘重开，读取 Source、`sch_Netlist.getNetlist("JLCEDA")` 和 `sch_ManufactureData.getBomFile` 的 CSV 输出。实际收到的 BOM 以制表符分隔，部分行包含多个位号。
6. 核对修改前后的器件、网络、采购编号、物料分组和格式诊断。正常运行时可对照本页和[逐例摘要](cli-observations.json)。只对该次测试中选取的字段和输入版本负责。

## 对立项的影响

“可编辑属性”和“允许换型”应独立授权。遇到新标称值与已有物料绑定冲突时，计划停止交付并提示核料。换型即使通过软件内部兼容校验，也仍需工程师确认器件适用性。
