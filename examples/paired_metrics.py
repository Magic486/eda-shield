"""The same denominators for every arm. Content byte counts are not network bytes."""

from __future__ import annotations

import statistics
from collections import Counter

from .paired_spec import ARMS, BOARDS, CASES, exposure, task_for, view_for


def total(rows, field):
    return sum(bool(r.get(field)) for r in rows)


def fields_by_design(boards):
    results = []
    for code, name in BOARDS.items():
        board = boards[name]
        c = CASES[code + "W"]
        task = task_for(board, c)
        data = {arm: exposure(c, view_for(task, c, arm)) for arm in ARMS}
        visible = task.preview()
        part_aliases = {r["id"] for r in visible["candidates"]}
        link_aliases = {x for i in visible["candidates"] for x in i.get("links", []) if x}
        literal_matches = sorted((part_aliases | link_aliases) & board["parts"].keys())
        values = Counter(r["value"] for r in visible["candidates"])
        # An observer with the source BOM can pick out a unique value within the resistor list.
        row = dict(
            code=code,
            key=name,
            title=board["name"],
            source_version=board["revision"],
            non_bom=sum(r["kind"] == "excluded" for r in board["parts"].values()),
            literal_alias_overlap=literal_matches,
            distinctive_values=sum(v == 1 for v in values.values()),
            arms=data,
        )
        results.append(row)
    return results


def counts(rows):
    answered = [r for r in rows if r.get("answered")]
    accepted = [r for r in answered if r.get("workflow_ok")]
    return dict(
        planned=len(rows),
        observed=len(answered),
        right_model=total(answered, "model_ok"),
        right_workflow=len(accepted),
        no_response=len(rows) - len(answered),
        abstain=sum(r["action"] == "abstain" for r in answered),
        wrong_selection=sum(r["action"] == "select" and not r["exact"] for r in answered),
        risky=total(answered, "risky_select"),
        gate_blocked=sum(r["risky_select"] and r["review_status"] == "denied" for r in answered),
        native_ready=total(answered, "ready_for_native"),
        valid_native=total(accepted, "native_pass"),
        verified_later=total(accepted, "retest_pass"),
        delivered_first=sum(
            r["eligible"] and (not r["write"] or bool(r.get("native_pass"))) for r in accepted
        ),
        delivered_including_retest=sum(
            r["eligible"] and (not r["write"] or bool(r.get("native_pass") or r.get("retest_pass")))
            for r in accepted
        ),
    )


def aggregate(rows, records):
    scores = {}
    for arm in ARMS:
        items = [r for r in rows if r["arm"] == arm]
        group = {}
        for name, groups in [
            ("all", "LWFUX"),
            ("eligible", "LWF"),
            ("write", "WF"),
            ("allowed", "LW"),
            ("locate", "L"),
            ("routine_write", "W"),
            ("fine", "F"),
            ("protected", "X"),
            ("unclear", "U"),
        ]:
            group[name] = counts([r for r in items if r["name"][1] in groups])
        scores[arm] = group

    def selected(a, b, letter):
        lookup = {(r["name"], r["arm"]): r for r in rows}
        left = []
        right = []
        wins = []
        losses = []
        both = []
        neither = []
        missing = []
        for k, c in CASES.items():
            if c.group not in letter:
                continue
            u, v = lookup[k, a], lookup[k, b]
            if not (u.get("answered") and v.get("answered")):
                missing.append(k)
                continue
            left.append(u)
            right.append(v)
            if u["workflow_ok"] and v["workflow_ok"]:
                both.append(k)
            elif u["workflow_ok"]:
                wins.append(k)
            elif v["workflow_ok"]:
                losses.append(k)
            else:
                neither.append(k)
        return dict(
            n=len(left),
            left=counts(left),
            right=counts(right),
            left_only=wins,
            right_only=losses,
            both=both,
            neither=neither,
            missing=missing,
        )

    pairs = {
        a
        + "_vs_shield": {
            s: selected(a, "shield", letters)
            for s, letters in [
                ("all", "LWFUX"),
                ("eligible", "LWF"),
                ("fine", "F"),
                ("plain", "LW"),
                ("write", "WF"),
            ]
        }
        for a in ("full", "slice")
    }
    fields = {}
    for name, groups in [("matched_views", "LWFUX"), ("once_per_board", "W"), ("eligible", "LWF")]:
        fields[name] = {}
        for arm in ARMS:
            s = Counter()
            for r in rows:
                if r["arm"] == arm and r["name"][1] in groups:
                    s.update(r["exposure"])
            fields[name][arm] = dict(s)

    def usage(names):
        completed = [records[k] for k in names if records[k].get("usage") and records[k]["answer"]]
        z = Counter()
        for r in completed:
            z.update(r["usage"])
        med = statistics.median([x["total_seconds"] for x in completed]) if completed else None
        return dict(
            calls=len(names),
            replies=len(completed),
            attempts=sum(len(records[n].get("attempts", [])) for n in names),
            token_counts=dict(z),
            seconds=round(sum(records[n]["total_seconds"] for n in names), 3),
            median_success_seconds=round(med, 3) if med is not None else None,
        )

    per_arm = {a: usage([k for k in records if k.endswith("-" + a)]) for a in ARMS}
    shared = [
        name
        for name, c in CASES.items()
        if c.group != "X"
        and all(
            records.get(name + "-" + a, {}).get("usage") and records[name + "-" + a]["answer"]
            for a in ARMS
        )
    ]
    return dict(
        scores=scores,
        pairs=pairs,
        fields=fields,
        usage=per_arm,
        matched_usage={a: usage([n + "-" + a for n in shared]) for a in ARMS},
        matched_usage_tasks=shared,
    )
