"""Recreate ONLY the fixed public prompts on disk. No calls to a model."""

from __future__ import annotations

import argparse
import hashlib
import tempfile
from pathlib import Path

from eda_shield.common import load, require
from eda_shield.project import fresh_output

from .paired_ablation import hashes, messages
from .paired_followup import REFINED
from .paired_replay import ROOT, boards_from, verify_protocol
from .paired_signals import signal_task
from .paired_spec import BOARDS, CASES, plan, prompt, task_for, view_for


def inputs(boards, protocol, include_followup=False):
    expected = verify_protocol(protocol, {})
    require(plan(boards) == protocol["calls"], "INPUT", "工程和冻结的输入不匹配。")
    results = {}
    for key, sha in expected.items():
        name, arm = key.split("-")
        case = CASES[name]
        task = task_for(boards[case.board], case)
        data = prompt(case, view_for(task, case, arm)).encode("utf8")
        require(hashlib.sha256(data).hexdigest() == sha, "DIGEST", "提示内容变动。")
        results[key] = data
    if include_followup:
        for code, name in BOARDS.items():
            case = CASES[code + "F"]
            task = signal_task(boards[name], case)
            results[case.name + "-refined"] = prompt(case, task.preview()).encode("utf8")
            assert (
                hashlib.sha256(results[case.name + "-refined"]).hexdigest()
                == REFINED[case.name + "-shield"]
            )
        assert hashes(boards) == load(Path(__file__).with_name("paired_ablation_hashes.json"))
        results.update({key: text.encode("utf8") for key, text in messages(boards)})
    return results


def write_inputs(sources, ledger, output, include_followup=False):
    if not __debug__:
        raise RuntimeError("生成前需要启用 Python 断言。")
    out = fresh_output(output, sources, ledger)
    protocol = load(ledger / "protocol.json", 1_000_000)
    messages = inputs(boards_from(sources), protocol, include_followup)
    with tempfile.TemporaryDirectory(prefix=".shield-input-", dir=out.parent) as temp:
        workspace = Path(temp) / "prompts"
        workspace.mkdir()
        for key, content in messages.items():
            with (workspace / (key + ".txt")).open("xb") as stream:
                stream.write(content)
        fresh_output(out, sources, ledger)
        workspace.rename(out)
    print("已在本地重建", len(messages), "份公开工程提示，未向模型发送。")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("sources", type=Path, help="五份固定版本公开样例所在的父目录。")
    p.add_argument("output", type=Path, help="本地新建目录，包含整板提示，请留意共享范围。")
    p.add_argument("--ledger", type=Path, default=ROOT)
    p.add_argument(
        "--include-followup", action="store_true", help="另生成五道精细用途和六道单项信息补测题。"
    )
    opts = p.parse_args()
    write_inputs(opts.sources, opts.ledger, opts.output, opts.include_followup)
