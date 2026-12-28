"""Enumerate plausible target substitutions through the actual model adapter.

This is exhaustive only over equal-cardinality, distinct choices of visible resistors.
No probabilities, independent incidents or newly observed model errors are implied.
"""

from __future__ import annotations

from collections import Counter
from copy import deepcopy
from itertools import combinations
from math import comb

from eda_shield.common import digest
from eda_shield.domain import Task
from eda_shield.model import make_proposal
from eda_shield.review import review

from .paired_signals import signal_task
from .paired_spec import CASES, task_for


def substitutions(task, desired):
    """Use the same select format and serving adapter that expands a genuine response."""
    target = set(desired)
    refs = task.refs
    assert target <= set(refs.values())
    count = task.policy["task"]["count"]
    assert count == len(desired) == len(target) and count in (1, 2)
    view = task.preview()
    good, bad = Counter(), Counter()
    same_value, one_off = Counter(), Counter()

    def signature(objects):
        return sorted(task.board["parts"][r]["value"] for r in objects)

    truth = signature(target)
    details = []
    for ids in combinations(sorted(refs), count):
        chosen = {refs[i] for i in ids}
        proposal = make_proposal(
            view, dict(action="select", ids=list(ids), field="none", reason="")
        )
        decision = review(task, proposal, task.board["revision"])
        status = decision.code
        assert (decision.status == "ready") == (status == "REVIEW")
        if chosen == target:
            good[status] += 1
        else:
            bad[status] += 1
            if signature(chosen) == truth:
                same_value[status] += 1
            if len(chosen - target) == 1:
                one_off[status] += 1
        details.append((sorted(chosen), status))
    assert sum(good.values()) == 1 and sum(bad.values()) == comb(len(refs), count) - 1
    return dict(
        candidates=len(refs),
        count=count,
        legal=dict(good),
        wrong=dict(bad),
        same_value=dict(same_value),
        one_off=dict(one_off),
        verdicts=digest(details),
    )


def constrained(base, case, use_path=True):
    """Post-hoc local constraints. No reference designators, grants or visible fields added."""
    assert case.group == "W"
    policy = deepcopy(base.policy)
    if case.name == "EW":
        policy["required_roles"] = ["sensor_clock", "sensor_data"]
    if case.name in ("RW", "IW", "PW"):
        policy["required_values"] = {"RW": ["100kΩ"], "IW": ["2kΩ"], "PW": ["1MΩ", "1MΩ"]}[
            case.name
        ]
    if case.name == "PW" and use_path:
        policy["chain_ends"] = ["BAT", "GND"]
    return Task(base.board, policy, base.ticket)


def coverage(boards):
    rows = []
    for c in CASES.values():
        if c.group not in "WF":
            continue
        b = boards[c.board]
        base = task_for(b, c)
        policy = deepcopy(base.policy)
        policy["grants"] = {r: policy["grants"][r] for r in c.refs}
        restricted = Task(b, policy, base.ticket)
        assert restricted.preview() == base.preview()
        row = dict(
            case=c.name, broad=substitutions(base, c.refs), exact=substitutions(restricted, c.refs)
        )
        if c.group == "F":
            row["signals"] = substitutions(signal_task(b, c), c.refs)
        else:
            strict = constrained(base, c)
            assert strict.preview() == base.preview()
            row["local"] = substitutions(strict, c.refs)
            if c.name == "PW":
                row["values_only"] = substitutions(constrained(base, c, False), c.refs)
        rows.append(row)
    return rows


def coverage_total(rows, key, groups="WF", subset="wrong"):
    cases = [r[key] for r in rows if r["case"][1] in groups and key in r]
    counts = sum((Counter(r[subset]) for r in cases), Counter())
    failed = sum(counts.values()) - counts["REVIEW"]
    return dict(
        tasks=len(cases),
        accepted_valid=sum(r["legal"].get("REVIEW", 0) for r in cases),
        blocked=failed,
        waiting=counts["REVIEW"],
        attempts=sum(counts.values()),
        by_code=dict(counts),
    )
