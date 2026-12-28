"""Post-hoc information ablation. Every example here is outside the primary score."""

from __future__ import annotations

import hashlib
from copy import deepcopy

from eda_shield.common import digest
from eda_shield.domain import Task

from .paired_score import evaluate
from .paired_spec import CASES, exposure, prompt, task_for

# Select no components, expose no new edge and provide the exact same instruction.
VARIANTS = {
    "RW-control": {},
    "RW-voltage": {"3V3": "supply_3v3"},
    "RW-signal": {"PAIR": "pairing_signal"},
    "RW-both": {"PAIR": "pairing_signal", "3V3": "supply_3v3"},
    "IW-indicator": {"BUS_LED_A": "indicator"},
    "PW-battery": {"BAT": "battery_supply", "VBAT_ADC": "battery_sense"},
}


def probe_task(board, run):
    c = CASES[run[:2]]
    t = task_for(board, c)
    policy = deepcopy(t.policy)
    assert VARIANTS[run].keys() <= policy["roles"].keys()
    policy["roles"].update(VARIANTS[run])
    updated = Task(board, policy, digest(["probe", t.ticket, run])[:32])
    a, b = t.preview(), updated.preview()
    assert set(a["roles"]) == set(b["roles"])
    assert sum(a["roles"][k] != v for k, v in b["roles"].items()) == len(VARIANTS[run])
    assert all(a[k] == b[k] for k in ("candidates", "can_ask", "task"))
    return updated


def messages(boards):
    for key in VARIANTS:
        c = CASES[key[:2]]
        task = probe_task(boards[c.board], key)
        yield key, prompt(c, task.preview())


def hashes(boards):
    return {k: hashlib.sha256(v.encode("utf-8")).hexdigest() for k, v in messages(boards)}


def probe_rows(boards, records):
    for key in VARIANTS:
        c = CASES[key[:2]]
        base = task_for(boards[c.board], c)
        t = probe_task(boards[c.board], key)
        exposed = exposure(c, t.preview())
        r = evaluate(c, t, "shield", records.get(key, {}).get("answer", ""))
        r.update(
            run=key,
            reused=False,
            exposure=exposed,
            policy_digest=digest(t.policy),
            additional_bytes=exposed["payload_bytes"]
            - exposure(c, base.preview())["payload_bytes"],
            changed_labels=len(VARIANTS[key]),
        )
        yield r
