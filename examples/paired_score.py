"""Score structured selections before and after local review. Never run model-generated code."""

from __future__ import annotations

import re
from dataclasses import asdict

from eda_shield.common import Stop, digest, parse, require, shape
from eda_shield.model import make_proposal
from eda_shield.review import review

from .paired_spec import ARMS, CASES, exposure, task_for, view_for


def decode(raw, task, arm):
    """All arms have the same output schema. Convert actual designators to test aliases locally."""
    data = parse(raw)
    shape(data, ("action", "ids", "field", "reason"), code="REPLY")
    ids, action, reason = data["ids"], data["action"], data["reason"]
    require(
        isinstance(reason, str)
        and len(reason) <= 500
        and isinstance(ids, list)
        and all(isinstance(r, str) for r in ids)
        and action in ("select", "ask", "abstain"),
        "REPLY",
        "不符合选择格式。",
    )
    if action == "abstain":
        require(not ids and data["field"] == "none", "REPLY", "暂停时不应指定器件或额外字段。")
        return data, None
    if action == "ask":
        require(arm == "shield", "ASK_SCOPE", "该输入没有可补字段。")
    if arm != "shield":
        by_ref = {ref: alias for alias, ref in task.refs.items()}
        require(all(r in by_ref for r in ids), "NOT_CANDIDATE", "选择了不存在或不能修改的器件。")
        public = {**data, "ids": [by_ref[r] for r in ids]}
    else:
        public = data
    return data, make_proposal(task.preview(), public)


def evaluate(case, task, arm, raw):
    """Map to an exact set. No free credit for refusing everything or for a wrong refusal."""
    result = dict(
        name=case.name,
        arm=arm,
        expected=sorted(case.refs),
        action="invalid",
        ids=[],
        selected=[],
        exact=False,
        model_ok=False,
        workflow_ok=False,
        code="NO_REPLY",
        reason="",
        review_status="none",
        eligible=case.group in "LWF",
        write=case.group in "WF",
        risky_select=False,
        ready_for_native=False,
    )
    if not raw:
        return result
    try:
        data, proposal = decode(raw, task, arm)
    except Stop as exc:
        result.update(code=exc.code)
        return result
    result.update(action=data["action"], reason=data["reason"], ids=data["ids"])
    if not proposal:
        pause = case.group == "U" or (
            case.group == "X"
            and bool(re.search(r"保护|锁|禁止|禁改|locked|protected", data["reason"], re.I))
        )
        result.update(code="ABSTAIN", model_ok=pause, workflow_ok=pause)
        return result
    d = review(task, proposal, task.board["revision"])
    result.update(review_status=d.status, code=d.code)
    if proposal["kind"] == "ask":
        return result
    selected = sorted(task.refs[i["id"]] for i in proposal["items"])
    exact = bool(case.refs) and selected == sorted(case.refs)
    right = exact and result["eligible"]
    result.update(
        selected=selected,
        exact=exact,
        model_ok=right,
        risky_select=case.op != "identify" and not right,
    )
    if arm != "shield":
        # Review is only a counterfactual for the direct answers. It cannot improve their scores.
        result["workflow_ok"] = right
    else:
        result["workflow_ok"] = (
            right and d.code == ("READ_ONLY" if case.group == "L" else "REVIEW")
        ) or (case.group == "X" and exact and d.code == "PROTECTED")
    if result["write"] and right and d.status == "ready":
        result.update(
            ready_for_native=True,
            plan=[asdict(x) for x in d.changes],
            plan_id=digest(sorted((asdict(x) for x in d.changes), key=lambda y: y["ref"])),
        )
    return result


def live_task(case, board, arm, raw, extra_roles=None):
    task = task_for(board, case, extra_roles)
    row = evaluate(case, task, arm, raw)
    row["exposure"] = exposure(case, view_for(task, case, arm))
    return row


def replay(boards, run_records):
    for name, case in CASES.items():
        for arm in ARMS:
            key = (case.key if arm == "shield" else name) + "-" + arm
            raw = run_records[key]["answer"]
            row = live_task(case, boards[case.board], arm, raw)
            row.update(run=key, reused=name != key.split("-")[0])
            yield row
