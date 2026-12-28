# 模型接入和实验边界

## 不借助模型也能复核

工具接受同一份结构化建议。直接导入 JSON、演练用的固定输入、本机语义模型或可选的 OpenAI 请求会进入同一套审批流程。没有模型能选择采购料号、决定保护范围或直接调用 EDA。

| 路径 | 模型参与的部分 | 当前证据 |
|---|---|---|
| 离线导入 | 无 | 两个公开原理图完成嘉立创原生写回 |
| 本机中文语义匹配 | 从一句中文判断任务类别，模型不读工程。程序在局部视图中按用途和连接关系匹配器件 | 实际运行 text2vec，12 句试题中 7 句达到预期 |
| 本机小语言模型 | 从给定电阻中直接选择代号或补问 | Qwen2.5-0.5B-Instruct 的七次限长输出均未获接纳，保留失败结果 |
| 可选 OpenAI | 从临时代号中选器件、请求补充或放弃 | 已验证请求结构与本机 HTTP 接收端，未进行付费线上验证 |

这四种方式的工作不同，结果不能直接用作模型能力排名。12 句分类题没有测试人工作业耗时，不能作为 12 项跨工程对照的替代。

## 在本机启用中文识别

默认启动无需模型。可选路径使用 [shibing624/text2vec-base-chinese](https://huggingface.co/shibing624/text2vec-base-chinese/tree/183bb99aa7af74355fb58d16edf8c13ae7c5433e)。实测环境为 Python 3.12.7、torch 2.13.0、transformers 5.15.1，采用 CPU、平均池化和向量余弦相似度。下面的安装与下载命令需要网络与额外磁盘空间。模型不随项目分发，已有同版缓存可跳过下载。请使用独立 Python 环境。

```powershell
python -m pip install torch transformers huggingface_hub
hf download shibing624/text2vec-base-chinese --revision 183bb99aa7af74355fb58d16edf8c13ae7c5433e --include "*.json" "vocab.txt" "model.safetensors" --local-dir private/encoder
python -m examples.intent_trial --encoder private/encoder
python -m eda_shield ui --encoder private/encoder
```

若指定版本位于当前用户的默认 Hugging Face 缓存，可直接使用 `python -m eda_shield ui --encoder`。本机运行时禁用自动下载，要求 safetensors，核对权重文件 SHA-256，不启用仓库自定义模型代码。启动会载入模型，可能需要几十秒。浏览器中的“本地识别”只输入一句任务描述，展示推断的类别和最高相似度。相似度不表示正确概率。

支持的四种意图为传感器上拉、USB 串阻、CC 下拉和使能上拉。若第一名低于 0.65 或相对第二名的差距小于 0.05，则暂停。若模型推断与本机预先设定的任务不同，也停止处理。规则依靠工程师事先给出的网络用途标注。信息不足时请求有限补充，不允许根据真实位号猜测或自行扩大权限。

## 小样本测量

[开发用 7 句](intent-calibration.json)用于确定阈值。改换措辞后的 [12 句测试](../examples/intent-sentences.json)包含 9 条明确需求和 3 条应主动暂停的需求。后者包括模糊表述、任务超出范围和候选未定。执行时逐句保存所有类别得分，见[原始记录](intent-12.json)。

- 9 条明确需求识别对 4 条，另外 5 条都暂停。少量试题中未出现明确需求被归到另一类的情况。
- 3 条应暂停的需求均暂停。全部 12 条有 7 条符合预期。CC 下拉的两种措辞都被误拒绝。
- 以第一条可识别的句子走后续匹配时，A 板需要审批，B 板触发跨区保护，缺少用途信息时请求补充。这个试验使用自制样板，测试的是本机程序的匹配和规则执行。
- 题目由开发者构造，不是独立用户样本。数据未覆盖不同语言、新器件类别、复杂多指令或多页原理图。后续更改阈值须使用新的留出题。

## 未通过的直接生成试验

对 [ONNX Community 版 Qwen2.5-0.5B-Instruct](https://huggingface.co/onnx-community/Qwen2.5-0.5B-Instruct/tree/22942cb7d7ba4cc81bb4673549ca4d4614469b5e) 使用 CPU INT8 贪心生成，上限 24 个输出词元。输入含自制板 A/B、隐去用途的样板、EnvMon、打乱候选顺序以及隐藏不同字段的版本。六次没有在上限内正常结束，另一次回答不符合约定语法。这反映了本次提示、模型与输出限制的组合。不能据此断言所有小模型都无法完成任务。

[保留的提示与失败结果](qwen-first.json) · [原始重放程序](../examples/qwen_trial.py)。重放只需固定版本的 tokenizer.json 和 onnx/model_int8.onnx 放在同一目录，运行 `python -m examples.qwen_trial 模型目录`。实测依赖 numpy、onnxruntime 1.24.3、tokenizers 0.22.2。脚本只读取提示并比较结果，不能写工程。

另试过限定为多选项中的一个字符，同一输入调换类别顺序时输出偏移明显。[开发用记录](intent-calibration.json)中的 qwen_best_by_rotation 为五次轮换的实际类别序号，从 1 开始。只作为选型依据，不参与自动授权。

## 云端使用条件

[可选的请求与审批步骤](WORKFLOW.md)说明了完整正文预览、独立凭据和收费。未配置时依然可以复制分享预览并在独立会话中离线交换提案。请先确定项目允许透露哪些信息。
