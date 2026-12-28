"""Additional analyses, kept separate from responses in the fixed primary protocol."""

from __future__ import annotations

import hashlib
from collections import Counter

from eda_shield.common import digest

from .paired_coverage import coverage, coverage_total
from .paired_metrics import counts
from .paired_score import evaluate
from .paired_signals import signal_task
from .paired_spec import BOARDS, CASES, exposure, prompt, task_for

# SHA-256 of plain UTF-8 inputs in docs/PAIRED-FOLLOWUP.md.
REFINED = {
    "EF-shield": "6e5127877bf193321439c18673571feeacf3207e9637409c217f63f9d82ab27f",
    "CF-shield": "e0b05f50b593e64cdcfdb7205458c7131a05dbe8c380fd97b5af313a708bc437",
    "RF-shield": "477c7c37b180aaa0d5311bec7dce6d1de4ab2142a7799df1a6750ef8a367ced0",
    "PF-shield": "8d6e3d29c3e13d1a1a19ed90b4181300d5665b159e72ca02d1b53d77bc18a088",
    "IF-shield": "6a375f3b88190723614127a2fc0282a7d749d7e12febda9d836d7e5a6eb15505",
}


def refined_rows(boards, records):
    for code, key in BOARDS.items():
        c = CASES[code + "F"]
        run = c.name + "-shield"
        task = signal_task(boards[key], c)
        baseline = task_for(boards[key], c)
        v = task.preview()
        before = baseline.preview()
        assert task.refs == baseline.refs
        assert v["candidates"] == before["candidates"]
        assert v["ticket"] != before["ticket"]
        assert hashlib.sha256(prompt(c, v).encode("utf8")).hexdigest() == REFINED[run]
        row = evaluate(c, task, "shield", records.get(run, {}).get("answer", ""))
        row.update(
            run=run,
            reused=False,
            exposure=exposure(c, v),
            additional_bytes=exposure(c, v)["payload_bytes"] - exposure(c, before)["payload_bytes"],
            changed_labels=sum(v["roles"][a] != b for a, b in before["roles"].items()),
            policy_digest=digest(task.policy),
        )
        yield row


def totals(rows):
    groups = {
        "broad": coverage_total(rows, "broad"),
        "one_off": coverage_total(rows, "broad", subset="one_off"),
        "same_value": coverage_total(rows, "broad", subset="same_value"),
        "exact": coverage_total(rows, "exact"),
        "local_w": coverage_total(rows, "local", groups="W"),
        "local_f": coverage_total(rows, "signals", groups="F"),
        "values_only_pw": coverage_total(rows, "values_only"),
    }
    return groups


def distinct(boards):
    """Count unique signatures within the board. Never guess a real identity."""
    rows = []
    for code, key in BOARDS.items():
        task = task_for(boards[key], CASES[code + "W"])
        view = task.preview()
        components = view["candidates"]
        roles = view["roles"]
        degree = Counter(link for r in components for link in r["links"] if link)
        signatures = [[], [], []]
        for row in components:
            value = row["value"]
            ends = [link for link in row["links"] if link]
            signatures[0].append(value)
            signatures[1].append((value, tuple(sorted(degree[v] for v in ends))))
            signatures[2].append((value, tuple(sorted((degree[v], roles[v]) for v in ends))))
        v, t, r = [sum(c == 1 for c in Counter(sig).values()) for sig in signatures]
        assert v <= t <= r <= len(components)
        rows.append(dict(code=code, candidates=len(components), value=v, connectivity=t, roles=r))
    return rows


def detail(boards):
    scenarios = coverage(boards)
    return dict(combinations=scenarios, totals=totals(scenarios), uniqueness=distinct(boards))


def recovery_rows(primary, added):
    """Swap ONLY unavailable cells. W and X can share a run, so key this merge by task and arm."""
    replace = {(r["name"], r["arm"]): r for r in added}
    assert len(replace) == len(added)
    for row in primary:
        replacement = replace.pop((row["name"], row["arm"]), None)
        if replacement is not None:
            assert not row["answered"] and row["run"] == replacement["run"]
            assert row["exposure"] == replacement["exposure"]
            yield replacement
        else:
            yield row
    assert not replace


def paired_fine(initial, after):
    prior = {r["run"]: r for r in initial if r["arm"] == "shield" and r["name"][1] == "F"}
    valid = [r for r in after if r["answered"] and prior[r["run"]]["answered"]]
    return dict(
        initial=counts([prior[r["run"]] for r in valid]),
        refined=counts(valid),
        recovered=[
            r["name"] for r in valid if r["workflow_ok"] and not prior[r["run"]]["workflow_ok"]
        ],
        lost=[r["name"] for r in valid if not r["workflow_ok"] and prior[r["run"]]["workflow_ok"]],
    )
