"""Untrusted proposals may select aliases. Only local policy can select a material."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import asdict, dataclass
from secrets import token_hex

from .common import Stop, digest, require, shape
from .domain import Task, protected, resistor, validate_board, validate_policy


@dataclass(frozen=True)
class Change:
    ref: str
    op: str
    old: str
    new: str
    template: str = ""
    from_sku: str = ""
    to_sku: str = ""


@dataclass(frozen=True)
class Decision:
    status: str
    code: str
    detail: str
    changes: tuple[Change, ...] = ()
    approval: str = ""
    ask: str = ""

    def local(self):
        return asdict(self)

    @property
    def feedback(self):
        # Never return rule identifiers, local names, reviewer comments or stack traces.
        return {"status": "waiting" if self.status == "ask" else "received"}


def _check_item(task, item, locks):
    shape(item, ("id", "op", "old", "new"))
    require(
        all(type(v) is str and len(v) <= 32 for v in item.values()),
        "SCHEMA",
        "每项必须只含四个短文本字段。",
    )
    alias, op = item["id"], item["op"]
    policy, parts = task.policy, task.board["parts"]
    require(alias in task.refs, "UNKNOWN_ALIAS", "提案包含本次任务外的代号。")
    ref = task.refs[alias]
    part = resistor(parts, ref)
    require(op == policy["task"]["op"], "OP", f"{ref} 操作类型不属于本次任务。")
    require("value" in policy["fields"], "HIDDEN", "未授权分享当前阻值，不能确认建议依据。")
    require(item["old"] == part["value"], "OLD", f"{ref} 的原值与当前记录不一致。")
    new = item["new"]
    require(new == policy["task"]["target"], "TARGET", f"{ref} 目标未获批准。")
    if op == "identify":
        return Change(ref, op, part["value"], new)
    grant = policy["grants"].get(ref)
    require(grant and grant["op"] == op, "SCOPE", f"{ref} 没有获得该操作的写入授权。")
    nets = list(part["pins"].values())
    require(
        all(n.strip() for n in nets) and nets[0] != nets[1],
        "UNKNOWN_NET",
        f"{ref} 引脚未连接，或两端无法区分。",
    )
    for net in nets:
        require(
            net not in locks,
            "PROTECTED",
            f"{ref} 连接 {net}，{locks.get(net)}。本次不交付任何修改。",
        )
    to, sku = grant["to"], part["sku"]
    if op == "renumber":
        require(to not in parts, "COLLISION", f"{to} 已存在。")
        return Change(ref, op, ref, to, "", sku, sku)
    require(new != part["value"], "NO_CHANGE", f"{ref} 已经是目标阻值。")
    if op == "set_value":
        require(new == to, "TARGET", f"{ref} 新值超出授权。")
        require(
            not sku and not part["mpn"],
            "MATERIAL_BOUND",
            f"{ref} 绑定 {sku or part['mpn']}，单改阻值会保留旧物料。请人工核料并另行授权换型。",
        )
        return Change(ref, op, part["value"], new)
    # The only remaining operation is replace. No model-supplied SKU, part name or path.
    donor = resistor(parts, to)
    require(donor["value"] == new, "TARGET", f"{to} 不是指定的目标值。")
    require(
        donor["package"] and donor["package"] == part["package"],
        "PACKAGE",
        f"{ref} 与 {to} 封装不一致或缺失。",
    )
    require(
        sku
        and donor["sku"]
        and donor["sku"] != sku
        and donor["mpn"]
        and part["mpn"]
        and donor["mpn"] != part["mpn"],
        "MATERIAL",
        f"{ref} 与 {to} 物料身份无法区分，停止换型。",
    )
    return Change(ref, op, part["value"], new, to, sku, donor["sku"])


def _check_constraints(task, changes):
    """An optional local constraint, independent of the visibility of role labels."""
    policy = task.policy
    parts = [task.board["parts"][c.ref] for c in changes]
    if "required_values" in policy:
        require(
            sorted(p["value"] for p in parts) == sorted(policy["required_values"]),
            "VALUE_MISMATCH",
            "候选的原阻值组合与授权条件不同。",
        )
    if "chain_ends" in policy:
        # This checks adjacency, not the electrical behavior or loading of the junction.
        left, right = (set(p["pins"].values()) for p in parts)
        require(
            len(left) == len(right) == 2
            and all(n.strip() for n in left | right)
            and len(left & right) == 1
            and left ^ right == set(policy["chain_ends"]),
            "CHAIN_MISMATCH",
            "两颗电阻未共享唯一中点，或外端没有连接指定网络。",
        )
    if "required_roles" not in policy:
        return
    matches = set()
    for label in policy["required_roles"]:
        refs = {
            ref
            for ref in policy["visible"]
            if any(
                policy["roles"].get(net) == label
                for net in task.board["parts"][ref]["pins"].values()
            )
        }
        require(
            len(refs) == 1 and not matches.intersection(refs),
            "SIGNAL_AMBIGUOUS",
            "要求的信号用途无法逐一确定候选。请在本机检查标注与可见范围。",
        )
        matches.update(refs)
    require(
        matches == {c.ref for c in changes},
        "SIGNAL_MISMATCH",
        "提案在授权范围内，但对象与指定信号用途不符。请核对通道、极性或支路。",
    )


def review(task: Task, proposal, current_revision: str) -> Decision:
    """Evaluate all preconditions again at execution. Rejections never carry a partial plan."""
    try:
        validate_policy(task.board, task.policy)
        require(
            task.board["revision"] == current_revision, "STALE", "工程已变更，请重新读取并审批。"
        )
        shape(proposal, ("kind", "ticket"), ("items", "field", "reason"))
        require(proposal["ticket"] == task.ticket, "TICKET", "提案来自其他任务或之前的补充步骤。")
        reason = proposal.get("reason", "")
        require(isinstance(reason, str) and len(reason) <= 500, "SCHEMA", "理由仅限简短文本。")
        if proposal["kind"] == "ask":
            shape(proposal, ("kind", "ticket", "field"), ("reason",))
            field = proposal["field"]
            require(
                field in task.preview()["can_ask"], "ASK_SCOPE", "所请求的字段不可补充或已提供。"
            )
            return Decision(
                "ask", "NEEDS_FIELD", "等待本人决定是否补充信息。尚未分享或写入。", ask=field
            )
        shape(proposal, ("kind", "ticket", "items"), ("reason",))
        items = proposal["items"]
        require(
            proposal["kind"] == "edit" and isinstance(items, list) and 1 <= len(items) <= 32,
            "SCHEMA",
            "需要 1 至 32 条结构化建议。",
        )
        locks = protected(task.board, task.policy)
        changes = tuple(_check_item(task, item, locks) for item in items)
        require(len({c.ref for c in changes}) == len(items), "REPEATED", "同一对象不得出现两次。")
        require(len(changes) == task.policy["task"]["count"], "COUNT", "提案数量与任务要求不符。")
        _check_constraints(task, changes)
        if task.policy["task"]["op"] == "identify":
            return Decision("read", "READ_ONLY", "只读候选，需由工程师确认判断。", changes)
        require(
            len({c.new for c in changes if c.op == "renumber"})
            == sum(c.op == "renumber" for c in changes),
            "COLLISION",
            "目标位号相互冲突。",
        )
        require(
            not ({c.template for c in changes} & {c.ref for c in changes}),
            "TEMPLATE",
            "同一批次不可改动换型模板。",
        )
        token = digest({"scope": task.binding, "proposal": proposal, "v": 1})
        return Decision("ready", "REVIEW", "本机规则通过，等待本人核对这批修改。", changes, token)
    except Stop as exc:
        return Decision("denied", exc.code, exc.detail)


def supplement(task: Task, proposal, field: str, current_revision: str) -> Task:
    decision = review(task, proposal, current_revision)
    require(
        decision.status == "ask" and decision.ask == field,
        "CONSENT",
        "只可补充本次请求的单个字段。",
    )
    policy = deepcopy(task.policy)
    require(field != "roles" or policy["roles"], "ROLE", "还没有在本机标注接口角色。")
    policy["fields"].append(field)
    return Task(deepcopy(task.board), policy, token_hex(16))


def authorized(task: Task, proposal, approval: str, current_revision: str):
    decision = review(task, proposal, current_revision)
    require(decision.status == "ready", decision.code, decision.detail)
    require(approval == decision.approval, "APPROVAL", "确认码与本次工程、权限或提案不匹配。")
    return decision.changes


def expected_board(task: Task, changes):
    """Independent expectation used for offline rehearsal and native readback."""
    result = deepcopy(task.board)
    parts = result["parts"]
    for c in changes:
        part = parts[c.ref]
        if c.op == "renumber":
            parts[c.new] = parts.pop(c.ref)
        elif c.op == "replace":
            donor = task.board["parts"][c.template]
            for key in ("value", "sku", "mpn"):
                part[key] = donor[key]
        elif c.op == "set_value":
            part["value"] = c.new
        else:
            raise Stop("OP", "只读提案不允许修改。")
    validate_board(result)
    return result
