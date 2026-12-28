"""Small offline comparison. The same private-language brief is the only input to each method."""

from __future__ import annotations

import argparse
import re
from pathlib import Path
from time import monotonic

from eda_shield.common import load, save
from eda_shield.intent import CLASSES, Encoder, classify

SYNONYMS = {
    "sensor_pullups": (
        "I²C 传感器数据线与时钟线的上拉",
        "传感器连接主控的数据和时钟电阻",
        "温湿度模块两条通信线拉到电源",
        "外设总线 SCL、SDA 到 VCC 的电阻",
    ),
    "usb_series": (
        "USB 差分信号上串接的匹配电阻",
        "USB 的 DP DM 串阻",
        "D+ D- 两条信号线串的电阻",
        "通用串行总线数据线上的串联阻值",
    ),
    "cc_pulldowns": (
        "Type C 接口 CC 下拉",
        "USB-C 配置通道接地的电阻",
        "CC1 和 CC2 到地的电阻",
        "C 口两根 CC 线下拉",
    ),
    "enable_pullup": ("使能引脚连到电源", "EN 接 VCC 电阻", "芯片启动使能的上拉", "使能脚拉高"),
    "unknown": (
        "电路上的一颗电阻",
        "不知道哪一颗，先不要改",
        "指示灯限流电阻",
        "复位电阻",
        "电源模块设计",
    ),
}
SIGNALS = {
    "sensor_pullups": r"sda|scl|i[2²]c|传感器|温湿度",
    "usb_series": r"d[+-]|[dD][pm]|usb.{0,6}(串|数据|差分)",
    "cc_pulldowns": r"cc[12]|(?<![a-z])cc(?![a-z])|配置通道",
    "enable_pullup": r"(?<![a-z])en(?![a-z])|使能",
}


def keyword(text):
    hits = [k for k, p in SIGNALS.items() if re.search(p, text, re.I)]
    return hits[0] if len(hits) == 1 else "unknown"


def compare_queries(enc, data):
    keys = [(k, label) for k, s in SYNONYMS.items() for label in (CLASSES[k], *s)]
    prototypes = enc.embed([label for _, label in keys])
    started = monotonic()
    keywords = [keyword(q) for q, _ in data]
    kw_ms = 1000 * (monotonic() - started)
    started = monotonic()
    embeds = enc.embed([x[0] for x in data])
    emb_ms = 1000 * (monotonic() - started)
    simple = embeds @ enc.prototypes.T
    expanded = embeds @ prototypes.T
    records = []
    for idx, (question, truth) in enumerate(data):
        first = dict(zip(CLASSES, simple[idx].tolist()))
        scores = expanded[idx].tolist()
        multi = {k: max(s for (job, _), s in zip(keys, scores) if job == k) for k in CLASSES}
        records.append(
            {
                "query": question,
                "expected": truth,
                "keyword": keywords[idx],
                "single": classify(first),
                "multi": classify(multi),
                "single_scores": {k: round(v, 5) for k, v in first.items()},
                "multi_scores": {k: round(v, 5) for k, v in multi.items()},
            }
        )
    summary = {}
    for name in ["keyword", "single", "multi"]:
        summary[name] = {
            "correct": sum(r[name] == r["expected"] for r in records),
            "correct_specific": sum(r[name] == r["expected"] != "unknown" for r in records),
            "correct_pause": sum(r[name] == r["expected"] == "unknown" for r in records),
            "false_pause": sum(r[name] == "unknown" != r["expected"] for r in records),
            "wrong_category": sum(
                r[name] != "unknown" and r["expected"] != "unknown" and r[name] != r["expected"]
                for r in records
            ),
            "unwanted_suggestion": sum(r["expected"] == "unknown" != r[name] for r in records),
        }
    return {
        "count": len(data),
        "summary": summary,
        "records": records,
        "keyword_total_ms": round(kw_ms, 2),
        "shared_embeddings_total_ms": round(emb_ms, 2),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--encoder")
    parser.add_argument("--out")
    args = parser.parse_args()
    start = monotonic()
    encoder = Encoder(args.encoder)
    output = {"cold_start_seconds": round(monotonic() - start, 2)}
    for group in ("intent-sentences", "intent-extra"):
        data = load(Path(__file__).with_name(group + ".json"))
        output[group] = compare_queries(encoder, data)
        print(group, output[group]["summary"], flush=True)
    if args.out:
        save(args.out, output)
