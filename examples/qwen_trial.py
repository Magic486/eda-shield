"""Optional, pinned ONNX inference. This module never loads a network model or remote code."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

from eda_shield.common import Stop, load, require

PINS = {
    "model_int8.onnx": "41834041ab1b29eff9fc592f1a29a1844133aea35832ea9fa91682be13016100",
    "tokenizer.json": "a8506e7111b80c6d8635951a02eab0f4e1a8e4e5772da83846579e97b16f61bf",
}


def parse_choice(reply):
    answer = reply.strip()
    if re.fullmatch(r"ASK (roles|links|value)", answer):
        return {
            "action": "ask",
            "field": answer.split()[1],
            "ids": [],
            "reason": "本地模型请求补充字段。",
        }
    require(
        re.fullmatch(r"D[1-9][0-9]?(?:[ ,，、\n]+D[1-9][0-9]?)*", answer),
        "LOCAL_REPLY",
        "本地模型未返回可识别的候选代号或补充请求。",
    )
    return {
        "action": "select",
        "field": "none",
        "ids": re.findall(r"D[0-9]+", answer),
        "reason": "本地模型选择，尚未人工确认。",
    }


class Qwen:
    def __init__(self, directory):
        try:
            import numpy as np
            import onnxruntime as ort
            from tokenizers import Tokenizer
        except ImportError as exc:
            raise Stop("LOCAL_DEPS", "本地推理需要 numpy、onnxruntime 和 tokenizers。") from exc
        self.np = np
        root = Path(directory)
        for filename, expected in PINS.items():
            with (root / filename).open("rb") as stream:
                require(
                    hashlib.file_digest(stream, "sha256").hexdigest() == expected,
                    "WEIGHTS",
                    "公开模型文件与指定版本不一致。",
                )
        self.tokenizer = Tokenizer.from_file(str(root / "tokenizer.json"))
        options = ort.SessionOptions()
        options.intra_op_num_threads = 4
        options.log_severity_level = 3
        self.session = ort.InferenceSession(
            str(root / "model_int8.onnx"), options, providers=["CPUExecutionProvider"]
        )

    def generate(self, text, limit=24):
        np = self.np
        original = self.tokenizer.encode(text).ids
        require(0 < len(original) <= 1536, "CONTEXT", "局部任务超过本地推理演示的长度上限。")
        ids, past, output = original, 0, []
        cache = [np.zeros((1, 2, 0, 64), dtype=np.float32) for _ in range(48)]
        keys = [f"past_key_values.{i}.{k}" for i in range(24) for k in ("key", "value")]
        for _ in range(limit):
            length = past + len(ids)
            inputs = {
                "input_ids": np.asarray([ids], dtype=np.int64),
                "attention_mask": np.ones((1, length), dtype=np.int64),
                "position_ids": np.arange(past, length, dtype=np.int64)[None, :],
                **dict(zip(keys, cache)),
            }
            values = self.session.run(None, inputs)
            next_id = int(values[0][0, -1].argmax())
            if next_id in (151645, 151643):
                return (
                    self.tokenizer.decode(output, skip_special_tokens=False),
                    len(original),
                    len(output),
                )
            output.append(next_id)
            cache, past, ids = values[1:], length, [next_id]
            del values
        raise Stop("LOCAL_LIMIT", "本地输出未在上限内结束，停止。")


def replay(directory):
    experiment = load(Path(__file__).resolve().parents[1] / "docs/qwen-first.json")
    model = Qwen(directory)
    for row in experiment["records"]:
        try:
            raw, _, _ = model.generate(row["prompt"], experiment["limit_tokens"])
            observed = parse_choice(raw)["action"]
        except Stop as exc:
            observed = exc.code
        print(row["name"], "实测", observed, "原记录", row["code"], flush=True)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="复现 0.5B 模型短回答失败记录，不执行提案")
    parser.add_argument("model_dir")
    replay(parser.parse_args().model_dir)
