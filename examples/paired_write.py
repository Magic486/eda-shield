"""Replay an exact, frozen correct selection on a checksum-matched public EDA copy.

This command does not contact a model. An output path is mandatory for an actual write.
"""

from __future__ import annotations

import argparse
import hashlib
from pathlib import Path

from eda_shield.common import Stop, digest, load, require
from eda_shield.native import deliver, inspect_project
from eda_shield.project import fresh_output, inventory
from eda_shield.review import review

from .paired_followup import REFINED
from .paired_ablation import VARIANTS, probe_task
from .paired_replay import ROOT, verify, verify_protocol
from .paired_score import decode, evaluate
from .paired_signals import signal_task
from .paired_spec import ARMS, CASES, SOURCES, prompt, task_for, view_for


def approved(case, board, arm, record, expected, refined=False, probe=None):
    require(case.group in "WF" and arm in ARMS, "TEST", "只复跑预先定义的合法修改题。")
    require(not refined or (case.group == "F" and arm == "shield"), "TEST", "仅支持精细用途组。")
    require(board["revision"] == SOURCES[case.board]["inventory"], "INPUT", "工程清单不一致。")
    task = signal_task(board, case) if refined else task_for(board, case)
    if probe:
        require(
            probe in VARIANTS and probe[:2] == case.name and not refined and arm == "shield",
            "TEST",
            "非固定补测编号。",
        )
        task = probe_task(board, probe)
    text = prompt(case, view_for(task, case, arm))
    require(
        hashlib.sha256(text.encode("utf-8")).hexdigest() == expected == record["prompt_sha256"]
        and not record["tools"]
        and record["usage"],
        "INPUT",
        "未找到有正式回执的同一输入。",
    )
    row = evaluate(case, task, arm, record["answer"])
    require(row["ready_for_native"], "TEST", "此条原始答复未选对全部目标，不能写入。")
    _, proposal = decode(record["answer"], task, arm)
    verdict = review(task, proposal, board["revision"])
    require(
        verdict.code == "REVIEW" and sorted(c.ref for c in verdict.changes) == sorted(case.refs),
        "TEST",
        "目标不匹配。",
    )
    for change in verdict.changes:
        if case.name == "EW":
            ok = (
                change.op,
                change.old,
                change.new,
                change.template,
                change.from_sku,
                change.to_sku,
            ) == ("replace", "4.7kΩ", "10kΩ", "R9", "C23162", "C25804")
        else:
            ok = (
                change.op == "renumber"
                and change.new == "R" + str(100 + int(change.ref[1:]))
                and change.from_sku == change.to_sku
            )
        require(ok, "TEST", "改版内容与固定演练不匹配。")
    return task, proposal, verdict


def reproduce(sources, key, phase, output=None):
    if not __debug__:
        raise RuntimeError("复核需要启用 Python 断言。")
    verify(ROOT)
    case_name, arm = key.split("-")
    case = CASES[case_name]
    if phase == "ablation":
        arm = "shield"
    protocol = load(ROOT / "protocol.json", 1_000_000)
    if phase == "primary":
        records = load(ROOT / "answers.json", 2_000_000)
    else:
        records = load(ROOT / "followup.json", 5_000_000)[phase]["answers"]
    require(key in records, "MISSING", "所选阶段没有这条记录。")
    if phase == "ablation":
        expected = load(Path(__file__).with_name("paired_ablation_hashes.json"))
    else:
        expected = REFINED if phase == "refined" else verify_protocol(protocol, records)
    src = sources / case.board
    if output is not None:
        fresh_output(output, sources, ROOT)
    require(inventory(src) == SOURCES[case.board]["files"], "INPUT", "只支持固定版本的公开样例。")
    scan = inspect_project(src, print)
    task, proposal, verdict = approved(
        case,
        scan.board,
        arm,
        records[key],
        expected[key],
        phase == "refined",
        key if phase == "ablation" else None,
    )
    for ch in verdict.changes:
        print(ch.ref, ch.op, ch.old, "→", ch.new)
    if output is None:
        print("只读核对完成，未生成副本。")
        return
    report = deliver(scan, task, proposal, verdict.approval, output, print)
    assert report["reopened"] and report["original_unchanged"]
    assert digest(inventory(output / "project")) == report["copy_revision"]
    print("专业版重开并核对通过", report["checks"])
    print(report["scope"])


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("sources", type=Path, help="已下载样例的父目录")
    ap.add_argument(
        "key",
        choices=[n + "-" + a for n, c in CASES.items() if c.group in "WF" for a in ARMS]
        + list(VARIANTS),
    )
    ap.add_argument(
        "--phase", choices=["primary", "secondary", "refined", "ablation"], default="primary"
    )
    ap.add_argument(
        "--write-copy", type=Path, help="只对校验一致、目标完全匹配的公开题执行写入，需新目录"
    )
    opts = ap.parse_args()
    try:
        reproduce(opts.sources, opts.key, opts.phase, opts.write_copy)
    except Stop as e:
        raise SystemExit(e.code + "  " + e.detail) from None
