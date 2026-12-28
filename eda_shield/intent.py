"""Optional offline intent matching. Decisions are suggestions, never authorizations."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

from .common import Stop, require
from .model import make_proposal

ENCODER_ID = "shibing624/text2vec-base-chinese"
ENCODER_REV = "183bb99aa7af74355fb58d16edf8c13ae7c5433e"
WEIGHTS = "0c855515479137398ce4ea985628548d4e8ed8c5764656dac966d6a24f39e721"
CLASSES = {
    "sensor_pullups": "传感器 I2C 总线的 SCL 和 SDA 上拉电阻",
    "usb_series": "USB 数据线 D+ 和 D- 上的串联电阻",
    "cc_pulldowns": "Type-C 的 CC1、CC2 下拉电阻",
    "enable_pullup": "芯片使能端 EN 的上拉电阻",
    "unknown": "其他，信息不够，无法确定具体对象",
}
PARENT_ROLE = {
    "supply_3v3": "supply",
    "battery_supply": "supply",
    "usb_data_positive": "usb_data",
    "usb_data_negative": "usb_data",
    "cc_channel_one": "usb_cc",
    "cc_channel_two": "usb_cc",
}
PATTERNS = {
    "sensor_pullups": [("supply", "sensor_data"), ("supply", "sensor_clock")],
    "usb_series": [("usb_data", "usb_data")] * 2,
    "cc_pulldowns": [("usb_cc", "ground")] * 2,
    "enable_pullup": [("supply", "enable")],
}


def classify(scores):
    """Heuristics calibrated on seven development sentences. Scores are not probabilities."""
    ordered = sorted(scores, key=scores.get, reverse=True)
    first = ordered[0]
    if first == "unknown" or scores[first] < 0.65 or scores[first] - scores[ordered[1]] < 0.05:
        return "unknown"
    return first


class Encoder:
    def __init__(self, path=None):
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
        os.environ["HF_HUB_DISABLE_PROGRESS_BARS"] = "1"
        if path is None:
            path = (
                Path.home()
                / ".cache/huggingface/hub"
                / ("models--" + ENCODER_ID.replace("/", "--"))
                / "snapshots"
                / ENCODER_REV
            )
        root = Path(path)
        require(
            (root / "model.safetensors").is_file(),
            "MISSING_MODEL",
            "未找到本地 text2vec 模型，请先准备文档中指定的权重。",
        )
        with (root / "model.safetensors").open("rb") as stream:
            require(
                hashlib.file_digest(stream, "sha256").hexdigest() == WEIGHTS,
                "WEIGHTS",
                "本机模型与指定权重不同。",
            )
        try:
            import torch
            from transformers import AutoModel, AutoTokenizer
        except ImportError as exc:
            raise Stop("ENCODER", "本地语义匹配需要 torch 和 transformers。") from exc
        torch.set_num_threads(min(torch.get_num_threads(), 4))
        self.torch = torch
        self.tokenizer = AutoTokenizer.from_pretrained(
            str(root), local_files_only=True, trust_remote_code=False
        )
        self.model = AutoModel.from_pretrained(
            str(root), local_files_only=True, trust_remote_code=False, use_safetensors=True
        )
        self.model.eval()
        self.prototypes = self.embed(list(CLASSES.values()))

    def embed(self, texts):
        require(
            0 < len(texts) <= 64
            and all(type(t) is str and 0 < len(t.strip()) <= 160 for t in texts),
            "BRIEF",
            "任务描述须为 1 到 160 个字符。",
        )
        tokens = self.tokenizer(texts, padding=True, truncation=False, return_tensors="pt")
        with self.torch.inference_mode():
            h = self.model(**tokens).last_hidden_state
            mask = tokens["attention_mask"].unsqueeze(-1)
            return self.torch.nn.functional.normalize((h * mask).sum(dim=1) / mask.sum(dim=1))

    def scores(self, texts):
        matrix = self.embed(texts) @ self.prototypes.T
        return [dict(zip(CLASSES, row)) for row in matrix.tolist()]


def select(view, intent):
    """The rule layer sees only approved links and roles, never the original files or grants."""
    require(intent in PATTERNS, "UNCERTAIN", "无法可靠区分任务，请具体说明要检查的接口。")
    require(
        view["task"]["job"] == intent,
        "INTENT_MISMATCH",
        "推断用途与已批准的任务不一致，请核对要求。",
    )
    for missing in ("value", "links", "roles"):
        if missing in view["can_ask"]:
            return make_proposal(
                view,
                {
                    "action": "ask",
                    "ids": [],
                    "field": missing,
                    "reason": "缺少进行唯一匹配的局部字段，请单独确认是否补充。",
                },
            )
    patterns = [tuple(sorted(pair)) for pair in PATTERNS[intent]]
    groups = {}
    for c in view["candidates"]:
        ends = c.get("links", [])
        if len(ends) != 2 or not all(ends) or ends[0] == ends[1]:
            continue
        labels = (view.get("roles", {}).get(net, "") for net in ends)
        roles = tuple(sorted(PARENT_ROLE.get(label, label) for label in labels))
        if roles in patterns:
            groups.setdefault(roles, []).append(c["id"])
    aliases = []
    for pattern in dict.fromkeys(patterns):
        found = groups.get(pattern, [])
        require(
            len(found) == patterns.count(pattern),
            "AMBIGUOUS",
            "可见范围中没有唯一匹配。请核对角色和候选范围，不执行修改。",
        )
        aliases.extend(found)
    return make_proposal(
        view,
        {
            "action": "select",
            "ids": aliases,
            "field": "none",
            "reason": "本机模型识别需求类别，按批准的局部连接与角色匹配。",
        },
    )
