"""Swap only the local candidate order on the same board. The logical request is unchanged."""

from __future__ import annotations

from copy import deepcopy

from eda_shield.common import canonical, digest
from eda_shield.domain import Task
from eda_shield.review import review

from .paired_faults import CONFUSIONS, suggested
from .paired_signals import signal_task
from .paired_spec import BOARDS, CASES, prompt, task_for


def permute_two(t, first, second):
    policy = deepcopy(t.policy)
    refs = policy["visible"]
    i, j = refs.index(first), refs.index(second)
    refs[i], refs[j] = refs[j], refs[i]
    # Use the same synthetic ticket to remove independent random noise from this measurement.
    # Never reuse a workspace or user approval across the two orders.
    other = Task(t.board, policy, t.ticket)
    assert other.binding != t.binding
    return other


def alias_swaps(boards):
    for code, key in BOARDS.items():
        c = CASES[code + "F"]
        target, foil = c.refs[0], CONFUSIONS[code]
        base = task_for(boards[key], c)
        swap = permute_two(base, target, foil)
        first = suggested(base, c.refs)
        second = suggested(swap, c.refs)
        old_id = first["items"][0]["id"]
        alt_id = second["items"][0]["id"]
        assert old_id != alt_id and swap.refs[old_id] == foil
        assert base.board == swap.board
        assert base.policy["grants"] == swap.policy["grants"]
        identical = canonical(base.preview()) == canonical(swap.preview())
        assert (prompt(c, base.preview()) == prompt(c, swap.preview())) == identical
        d1 = review(base, first, base.board["revision"])
        d2 = review(swap, first, swap.board["revision"])
        assert d1.code == "REVIEW"
        refined = signal_task(boards[key], c)
        revised = permute_two(refined, target, foil)
        # Remap the exact same chosen ID, not the proposed true designation.
        wrong = suggested(revised, [revised.refs[old_id]])
        fail = review(revised, wrong, revised.board["revision"])
        assert (
            review(revised, suggested(revised, [target]), revised.board["revision"]).code
            == "REVIEW"
        )
        yield dict(
            case=c.name,
            desired=target,
            foil=foil,
            alias_before=old_id,
            alias_after=alt_id,
            identical=identical,
            before=digest(base.preview()),
            after=digest(swap.preview()),
            original_code=d1.code,
            other_code=d2.code,
            refined_identical=canonical(refined.preview()) == canonical(revised.preview()),
            refined_code=fail.code,
        )
