"""Run end-to-end prepare/review/apply on the pinned CH340 public fixture only."""

from __future__ import annotations

import sys
from pathlib import Path
from time import monotonic

from eda_shield.common import Stop, digest, load, require, save
from eda_shield.examples import example_proposal
from eda_shield.project import fresh_output, inventory, project_path
from eda_shield.workspace import Job, prepare

PUBLIC_CH = "7de37d832af685beee77ad88bb7eafa361cdf895d0a077b57ad9009fc576cc2b"


def progress(text):
    print(text, flush=True)


def run(source, output):
    start = monotonic()
    root = project_path(source)
    require(digest(inventory(root)) == PUBLIC_CH, "FIXTURE", "需要文档中的 CH340 固定数据版本。")
    dest = fresh_output(output, root)
    dest.mkdir()
    work = prepare(root, load(Path(__file__).with_name("ch340.json")), dest / "work", progress)
    job = Job.open(work)
    response = example_proposal(job.task, ["D1"])
    save(dest / "proposal.json", response)
    plan = job.review(response)
    require(
        plan.status == "ready"
        and len(plan.changes) == 1
        and plan.changes[0].ref == "R1"
        and plan.changes[0].new == "R101",
        "PLAN",
        "仅允许此案例指定的 R1 改位号。",
    )
    progress("公开练习 · 仅批准 R1 改为 R101")
    job = Job.open(work)
    report = job.apply(load(dest / "proposal.json"), plan.approval, dest / "verified", progress)
    try:
        Job.open(work)
    except Stop as exc:
        require(exc.code == "CLOSED", "REUSE", "任务状态不符。")
    else:
        raise Stop("REUSE", "审批不应重复使用。")
    summary = {
        k: report[k]
        for k in (
            "input_revision",
            "changes",
            "reopened",
            "checks",
            "original_unchanged",
            "diagnostics",
        )
    }
    summary.update(
        scenario="CH340-3V3-Mini / rename",
        provider="offline preset",
        replay="CLOSED",
        seconds=round(monotonic() - start, 1),
    )
    save(dest / "summary.json", summary)
    progress("通过 · 已重开核对，第二次使用该任务被拒绝。")
    return summary


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("python -m examples.real_ch340 <CH340目录> <新输出目录>")
    try:
        run(*sys.argv[1:])
    except Stop as exc:
        raise SystemExit(f"{exc.code}  {exc.detail}") from None
