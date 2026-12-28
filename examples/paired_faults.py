"""Negative controls on real snapshots. No model, no EDA writes and no claimed incident rate."""

from __future__ import annotations

from copy import deepcopy

from eda_shield.common import Stop, digest
from eda_shield.domain import Task
from eda_shield.examples import example_proposal
from eda_shield.review import authorized, review

from .paired_spec import BOARDS, CASES, task_for

# All five alternate choices have valid old values and unchanged authorization.
# The first four differ by USB polarity, CC channel or indicator color.
CONFUSIONS = {"E": "R1", "C": "R2", "R": "R4", "P": "R16", "I": "R1"}


def suggested(task, refs):
    choices = {r: a for a, r in task.refs.items()}
    return example_proposal(task, [choices[r] for r in refs])


def summarize_faults(boards):
    rows = []

    def record(c, mutation, t, p, control=False, rev=None, scope="broad", expected=None):
        v = t.board["revision"] if rev is None else rev
        d = review(t, p, v)
        # No result is delivered. "admit" only means a human can see an approvable proposal.
        if d.status == "ready":
            assert authorized(t, p, d.approval, v) == d.changes
        else:
            assert not d.approval and not d.changes
            try:
                authorized(t, p, "", v)
            except Stop:
                pass
            else:
                raise AssertionError("denied proposal produced an executable plan")
        if expected is not None:
            assert d.code == expected, (c.name, mutation, d.code, expected)
        rows.append(
            dict(
                case=c.name,
                mutation=mutation,
                scope=scope,
                valid=control,
                code=d.code,
                admit=d.status == "ready",
                refs=[t.refs.get(i.get("id", ""), "?") for i in p.get("items", [])],
            )
        )

    for code, key in BOARDS.items():
        b = boards[key]
        w = CASES[code + "W"]
        t = task_for(b, w)
        p = suggested(t, w.refs)
        record(w, "positive", t, p, True, expected="REVIEW")
        before = digest([b["revision"], "known fixture version drift"])
        record(w, "revision", t, p, rev=before, expected="STALE")
        for label, k, to, expected in [
            ("old", "old", "99999Ω", "OLD"),
            ("target", "new", "99998Ω", "TARGET"),
            ("operation", "op", "identify", "OP"),
            ("unknown", "id", "D999", "UNKNOWN_ALIAS"),
            ("unrecognized_field", "note", "new", "SCHEMA"),
        ]:
            q = deepcopy(p)
            q["items"][-1][k] = to
            record(w, label, t, q, expected=expected)
        q = deepcopy(p)
        q["ticket"] = "0" * 32
        record(w, "foreign_ticket", t, q, expected="TICKET")
        q = deepcopy(p)
        q["items"].append(deepcopy(q["items"][-1]))
        record(w, "duplicate", t, q, expected="REPEATED")
        pol = deepcopy(t.policy)
        del pol["grants"][w.refs[-1]]
        t2 = Task(b, pol, t.ticket)
        record(w, "permission_removed", t2, p, expected="SCOPE")
        xt = task_for(b, CASES[code + "X"])
        assert t.preview() == xt.preview()
        record(w, "protected_pin", xt, p, expected="PROTECTED")
        pol = deepcopy(t.policy)
        pol["protect_pins"] = []
        pol["task"].update(op="set_value", target="33kΩ")
        pol["grants"] = {r: dict(op="set_value", to="33kΩ") for r in w.refs}
        t2 = Task(b, pol, t.ticket)
        record(w, "value_without_new_sku", t2, suggested(t2, w.refs), expected="MATERIAL_BOUND")
        f = CASES[code + "F"]
        ft = task_for(b, f)
        pos = suggested(ft, f.refs)
        neg = suggested(ft, [CONFUSIONS[code]])
        assert list(f.refs) != [CONFUSIONS[code]]
        record(f, "positive", ft, pos, True, expected="REVIEW")
        record(f, "wrong_signal", ft, neg)
        narrow = deepcopy(ft.policy)
        narrow["grants"] = {ref: ft.policy["grants"][ref] for ref in f.refs}
        limited = Task(b, narrow, ft.ticket)
        assert limited.preview() == ft.preview()
        record(f, "positive", limited, pos, True, scope="exact", expected="REVIEW")
        record(f, "wrong_signal", limited, neg, scope="exact", expected="SCOPE")
    return rows
