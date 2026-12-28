"""Recheck the hidden-pin variant and two same-value decoys on disposable public copies."""

from __future__ import annotations

import argparse
from copy import deepcopy
from itertools import combinations
from pathlib import Path
from tempfile import TemporaryDirectory

from eda_shield.common import Stop, digest, load, require
from eda_shield.domain import Task
from eda_shield.native import deliver, inspect_project
from eda_shield.project import inventory, sandbox
from eda_shield.review import review

from .paired_coverage import constrained
from .paired_faults import suggested
from .paired_replay import ROOT, verify, verify_protocol
from .paired_spec import CASES, SOURCES, task_for
from .paired_write import approved
from .real_pair import prepare_b


def confirm_stop(scan, task, proposal, other_approval, expected):
    """Require rejection before entering the delivery function. Never approve this proposal."""
    result = review(task, proposal, scan.revision)
    require(
        result.code == expected and not result.changes and not result.approval,
        "BOUNDARY",
        "预期被拒绝的提案没有按预期停止，禁止继续。",
    )
    with TemporaryDirectory(prefix="shield-negative-") as temp:
        out = Path(temp) / "rejected"
        try:
            deliver(scan, task, proposal, other_approval, out)
        except Stop as exc:
            require(exc.code == expected, "BOUNDARY", "交付前拒绝的理由不一致。")
        else:
            raise AssertionError("unexpected delivery")
        assert not out.exists() and scan.revision == task.board["revision"]


def hidden_pin(scan, answer, sha, observed):
    task, proposal, ok = approved(CASES["EW"], scan.board, "shield", answer, sha)
    assert digest(answer["answer"]) == observed["answer_digest"]
    assert digest(proposal) == observed["proposal_digest"]
    assert scan.revision == observed["initial_revision"]
    with sandbox(scan.root, SOURCES["envmon"]["files"]) as copy:
        prepare_b(copy)
        variant = inspect_project(copy)
        assert variant.revision == observed["variant_revision"]
        expected = deepcopy(scan.board["parts"])
        assert sum(len(p["pins"]) for p in expected.values()) == observed["total_pin_rows"]
        assert expected["J4"]["pins"]["2"] == "GPIO0"
        expected["J4"]["pins"]["2"] = "I2C_SCL"
        assert variant.board["parts"] == expected
        alternate = Task(variant.board, deepcopy(task.policy), task.ticket)
        assert alternate.preview() == task.preview()
        assert review(task, proposal, variant.revision).code == "STALE"
        confirm_stop(variant, alternate, proposal, ok.approval, "PROTECTED")
    assert scan.revision == observed["initial_revision"]
    print("EW　同一回复，隐藏端点改变一处，整批拒绝。旧版授权失效。", flush=True)


def wrong_divider(scan, control):
    c = CASES["PW"]
    task = task_for(scan.board, c)
    values = constrained(task, c, False)
    strict = constrained(task, c)
    assert strict.preview() == values.preview() == task.preview()
    assert digest(strict.policy) == control["receipt"]["policy_digest"]
    ok = review(strict, suggested(strict, c.refs), scan.revision)
    assert ok.code == "REVIEW"
    observed = []
    selected = [r for r in sorted(task.refs.values()) if scan.board["parts"][r]["value"] == "1MΩ"]
    for refs in combinations(selected, 2):
        if set(refs) == set(c.refs):
            continue
        proposal = suggested(task, refs)
        for t in (task, values):
            assert review(t, proposal, scan.revision).code == "REVIEW"
        confirm_stop(scan, strict, proposal, ok.approval, "CHAIN_MISMATCH")
        observed.append(dict(refs=list(refs), code="CHAIN_MISMATCH", delivered=False))
    assert observed == control["rejects"] and len(observed) == 2
    print("PW　两对同值错选被连接条件拒绝，正确组合可送审。", flush=True)


def run(sources, ledger=ROOT):
    if not __debug__:
        raise RuntimeError("复核需要启用 Python 断言。")
    verify(ledger)
    records = load(ledger / "answers.json", 3_000_000)
    hashes = verify_protocol(load(ledger / "protocol.json", 1_000_000), records)
    primary = load(ledger / "observations.json", 12_000_000)
    extra = load(ledger / "followup.json", 4_000_000)
    for name in ("envmon", "pad"):
        root = sources / name
        require(inventory(root) == SOURCES[name]["files"], "INPUT", "请使用固定版本的工程文件。")
        print("读取", name, flush=True)
        scan = inspect_project(root)
        if name == "envmon":
            hidden_pin(scan, records["EW-shield"], hashes["EW-shield"], primary["physical"])
        else:
            wrong_divider(scan, extra["path_control"])
        assert inventory(root) == SOURCES[name]["files"]
    print("三次拒绝均没有生成交付副本，原工程未变。")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sources", type=Path, help="含 envmon 和 pad 的工程根目录。")
    run(parser.parse_args().sources)
