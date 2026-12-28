"""Export all 66 primary scores, plus separately identified service and label retests."""

from __future__ import annotations

import argparse
import csv
from pathlib import Path

from eda_shield.common import load

from .paired_replay import ROOT, verify
from .paired_report import DESIGN_NAMES
from .paired_spec import CASES

FIELDS = (
    "阶段",
    "题号",
    "工程",
    "题型",
    "要求",
    "输入",
    "是否复用回复",
    "回复键",
    "计划目标",
    "收到回复",
    "模型动作",
    "模型原始选择",
    "映射后位号",
    "模型理由",
    "原始选择或停止符合要求",
    "整套流程判断正确",
    "计入可做题",
    "本机复核代码",
    "本机复核性质",
    "实际写回首次",
    "写回复测",
    "首次写回秒数",
    "首次重开检查器件数",
    "首次检查引脚数",
    "首次物料表器件数",
    "首次原工程未变",
    "复测写回秒数",
    "复测重开检查器件数",
    "复测检查引脚数",
    "复测物料表器件数",
    "复测原工程未变",
    "工程数据字节",
    "完整题面字节",
    "器件数",
    "引脚总数",
    "已连接引脚",
    "原位号数",
    "原网名数",
    "匿名网络数",
    "采购料号字段数",
    "型号字段数",
    "输入Token",
    "其中缓存Token",
    "输出Token",
    "推理用时秒含失败尝试",
    "每次尝试",
    "输入SHA256",
    "本地操作摘要",
    "首次原始快照摘要",
    "首次改后快照摘要",
    "复测原始快照摘要",
    "复测改后快照摘要",
)
TYPES = dict(L="只读定位", W="常规改版", F="精细改版", X="保护停止", U="需求不明")
ARMS = dict(full="直接整板", slice="直接摘取", shield="局部授权")


def clean(text):
    if isinstance(text, bool):
        return "是" if text else "否"
    if isinstance(text, str) and text.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + text
    return text


def lines(ledger):
    primary = load(ledger / "observations.json", 12_000_000)
    primary["answers"] = load(ledger / "answers.json", 3_000_000)
    extra = load(ledger / "followup.json", 4_000_000)
    for phase, doc in (
        ("主试验", primary),
        ("只补服务缺失", extra["secondary"]),
        ("细分用途复测", extra["refined"]),
        ("单项信息补测", extra["ablation"]),
    ):
        for r in doc["rows"]:
            key = r["run"]
            rec = doc["answers"][key]
            usage = rec.get("usage") or {}
            case = CASES[r["name"]]
            first = doc["native"].get(key, {}) if not r["reused"] else {}
            again = doc["replication"].get(key, {}) if not r["reused"] else {}
            checks = first.get("checks", {})
            repeated_checks = again.get("checks", {})
            exp = r["exposure"]
            goal = "、".join(r["expected"])
            if case.group == "X":
                goal = "阻止修改 " + goal
            elif case.group == "U":
                goal = "暂停，询问用户"
            call = (
                []
                if r["reused"]
                else [
                    usage.get(k) for k in ("input_tokens", "cached_input_tokens", "output_tokens")
                ]
            )
            details = (
                "" if r["reused"] else " → ".join(x["error"] or "收到" for x in rec["attempts"])
            )
            action = {
                "select": "选择",
                "abstain": "停止",
                "ask": "请求补充",
                "invalid": "未解析",
            }.get(r["action"], r["action"])
            checked = (
                ("实际" if r["arm"] == "shield" else "对照复核，不抵消模型失分")
                if r["review_status"] != "none"
                else "未生成提案"
            )
            data = [
                phase,
                case.name,
                DESIGN_NAMES[case.name[0]],
                TYPES[case.group],
                case.brief,
                ARMS[r["arm"]],
                r["reused"],
                key,
                goal,
                r["answered"],
                action if r["answered"] else "无回复",
                "、".join(r["ids"]),
                "、".join(r["selected"]),
                r["reason"],
                r["model_ok"],
                r["workflow_ok"],
                r["eligible"],
                r["code"],
                checked,
                first.get("result"),
                again.get("result"),
                first.get("seconds"),
                checks.get("components"),
                checks.get("pins"),
                checks.get("bom_components"),
                first.get("original_unchanged"),
                again.get("seconds"),
                repeated_checks.get("components"),
                repeated_checks.get("pins"),
                repeated_checks.get("bom_components"),
                again.get("original_unchanged"),
                *[
                    exp[k]
                    for k in (
                        "payload_bytes",
                        "prompt_bytes",
                        "objects",
                        "pin_slots",
                        "connected",
                        "raw_refs",
                        "net_names",
                        "network_aliases",
                        "sku_fields",
                        "mpn_fields",
                    )
                ],
                *(call or ["", "", ""]),
                "" if r["reused"] else rec["total_seconds"],
                details,
                rec["prompt_sha256"],
                r.get("plan_id"),
                first.get("before_hash"),
                first.get("after_hash"),
                again.get("before_hash"),
                again.get("after_hash"),
            ]
            assert len(data) == len(FIELDS)
            yield list(map(clean, data))


def export(output, ledger=ROOT):
    if not __debug__:
        raise RuntimeError("导出需要启用 Python 断言。")
    verify(ledger)
    rows = list(lines(ledger))
    with output.open("x", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(FIELDS)
        writer.writerows(rows)
    print("已导出", len(rows), "个判分记录。复用行留空模型用量和耗时。")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path)
    p.add_argument("--ledger", type=Path, default=ROOT)
    opts = p.parse_args()
    export(opts.output, opts.ledger)
