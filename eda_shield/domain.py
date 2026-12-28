"""The local board model, trusted grants and the small export vocabulary."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from .common import digest, require, shape

RESISTOR = re.compile(r"R[1-9][0-9]{0,6}")
VALUE = re.compile(r"(?:0|[1-9][0-9]{0,5})(?:\.[0-9]{1,4})?[mkMG]?Ω")
TICKET = re.compile(r"[0-9a-f]{32}")
FIELDS = ("value", "links", "roles")
ROLES = frozenset(
    (
        "supply",
        "supply_3v3",
        "battery_supply",
        "battery_sense",
        "pairing_signal",
        "indicator",
        "ground",
        "sensor_clock",
        "sensor_data",
        "aux_clock",
        "aux_data",
        "usb_data",
        "usb_cc",
        "usb_data_positive",
        "usb_data_negative",
        "cc_channel_one",
        "cc_channel_two",
        "indicator_red",
        "indicator_blue",
        "indicator_green",
        "enable",
        "reset",
        "other",
    )
)
JOBS = frozenset(("sensor_pullups", "usb_series", "cc_pulldowns", "enable_pullup", "selected"))
ACTIONS = ("identify", "renumber", "set_value", "replace")


def text_matches(regex, value):
    return isinstance(value, str) and regex.fullmatch(value) is not None


def unique_strings(items, code):
    require(
        isinstance(items, list)
        and all(type(k) is str and k for k in items)
        and len(set(items)) == len(items),
        code,
        "需要不重复的非空字符串列表。",
    )


def validate_board(board):
    shape(board, ("name", "revision", "parts"), code="BOARD")
    parts = board["parts"]
    require(
        isinstance(parts, dict)
        and parts
        and isinstance(board["revision"], str)
        and board["revision"]
        and isinstance(board["name"], str),
        "BOARD",
        "缺少工程或版本。",
    )
    identities = set()
    for ref, part in parts.items():
        shape(part, ("id", "kind", "pins", "value", "sku", "mpn", "package"), code="BOARD")
        require(
            isinstance(ref, str)
            and ref
            and isinstance(part["pins"], dict)
            and all(
                isinstance(k, str) and k and isinstance(v, str) for k, v in part["pins"].items()
            )
            and all(isinstance(v, str) for k, v in part.items() if k != "pins"),
            "BOARD",
            "器件或引脚数据不完整。",
        )
        require(part["id"] and part["id"] not in identities, "IDENTITY", "器件身份缺失或重复。")
        identities.add(part["id"])
    return parts


def resistor(parts, ref):
    require(text_matches(RESISTOR, ref) and ref in parts, "REF", "本机未找到指定的电阻位号。")
    part = parts[ref]
    require(
        part["kind"] == "resistor" and set(part["pins"]) == {"1", "2"},
        "TYPE",
        f"{ref} 无法确认为二端电阻。",
    )
    require(text_matches(VALUE, part["value"]), "VALUE", f"{ref} 阻值格式不支持。")
    return part


def validate_policy(board, policy):
    parts = validate_board(board)
    shape(
        policy,
        ("task", "visible", "fields", "roles", "grants", "protect_nets", "protect_pins"),
        optional=("required_roles", "required_values", "chain_ends"),
        code="POLICY",
    )
    task = policy["task"]
    shape(task, ("job", "op", "count", "target"), code="TASK")
    op, target = task["op"], task["target"]
    require(
        isinstance(task["job"], str)
        and task["job"] in JOBS
        and op in ACTIONS
        and type(task["count"]) is int
        and 1 <= task["count"] <= 32
        and (
            target == "match"
            if op == "identify"
            else target == "assigned" if op == "renumber" else text_matches(VALUE, target)
        ),
        "TASK",
        "目标任务、数量或目标值不支持。",
    )
    for key in ("visible", "fields", "protect_nets"):
        unique_strings(policy[key], "POLICY")
    require(
        task["count"] <= len(policy["visible"]) <= 64
        and set(policy["fields"]) <= set(FIELDS)
        and ("roles" not in policy["fields"] or "links" in policy["fields"]),
        "POLICY",
        "请检查可见范围和字段。分享角色需要先允许局部连接。",
    )
    for ref in policy["visible"]:
        resistor(parts, ref)
    nets = {net for part in parts.values() for net in part["pins"].values() if net.strip()}
    require(set(policy["protect_nets"]) <= nets, "UNKNOWN_NET", "指定的保护网络不存在。")
    roles = policy["roles"]
    require(
        isinstance(roles, dict)
        and roles.keys() <= nets
        and all(isinstance(role, str) and role in ROLES for role in roles.values()),
        "ROLE",
        "接口角色必须来自本机枚举并指向已知网络。",
    )
    if "required_roles" in policy:
        labels = policy["required_roles"]
        unique_strings(labels, "SIGNAL_POLICY")
        require(
            len(labels) == task["count"]
            and "other" not in labels
            and set(labels) <= set(roles.values()),
            "SIGNAL_POLICY",
            "每个目标需有一个已标注的明确用途，同一次改版中不能重复。",
        )
    if "required_values" in policy:
        values = policy["required_values"]
        require(
            isinstance(values, list)
            and len(values) == task["count"]
            and all(text_matches(VALUE, v) for v in values),
            "VALUE_POLICY",
            "原阻值条件应按目标数量填写，允许相同的值重复出现。",
        )
    if "chain_ends" in policy:
        ends = policy["chain_ends"]
        unique_strings(ends, "CHAIN_POLICY")
        require(
            task["count"] == len(ends) == 2 and set(ends) <= nets,
            "CHAIN_POLICY",
            "仅支持两颗电阻，需指定两个不同且存在的外端网络。",
        )
    require(isinstance(policy["protect_pins"], list), "POLICY", "请检查保护引脚。")
    for pin in policy["protect_pins"]:
        require(
            isinstance(pin, list)
            and len(pin) == 2
            and all(type(v) is str for v in pin)
            and pin[0] in parts
            and parts[pin[0]]["pins"].get(pin[1], "").strip(),
            "UNKNOWN_PIN",
            "无法确认受保护引脚的连接，任务停止。",
        )
    require(isinstance(policy["grants"], dict), "GRANT", "请检查本机写入授权。")
    for ref, grant in policy["grants"].items():
        require(ref in policy["visible"], "GRANT", "可改对象必须在本次可见范围内。")
        shape(grant, ("op", "to"), code="GRANT")
        action, to = grant["op"], grant["to"]
        require(action in ACTIONS[1:] and isinstance(to, str), "GRANT", "未知授权类型。")
        if action == "replace":
            resistor(parts, to)
        elif action == "renumber":
            require(text_matches(RESISTOR, to), "GRANT", "目标编号仅支持常规电阻位号。")
        else:
            require(text_matches(VALUE, to), "GRANT", "目标阻值格式不支持。")


def protected(board, policy):
    """Use all pins, including endpoints omitted from the external projection."""
    result = {net: "已锁定网络" for net in policy["protect_nets"]}
    for ref, pin in policy["protect_pins"]:
        result[board["parts"][ref]["pins"][pin]] = f"受保护端点 {ref}.{pin}"
    return result


@dataclass(frozen=True)
class Task:
    board: dict[str, Any]
    policy: dict[str, Any]
    ticket: str

    def __post_init__(self):
        require(text_matches(TICKET, self.ticket), "TICKET", "任务标识无效。")
        validate_policy(self.board, self.policy)

    @property
    def refs(self):
        return {f"D{i}": ref for i, ref in enumerate(self.policy["visible"], 1)}

    @property
    def binding(self):
        return digest({"board": self.board, "policy": self.policy, "ticket": self.ticket})

    def preview(self):
        """Construct new data, with no pass-through of file strings or user notes."""
        validate_policy(self.board, self.policy)
        task = self.policy["task"]
        fields = self.policy["fields"]
        names, roles, candidates = {}, {}, []
        for alias, ref in self.refs.items():
            part = self.board["parts"][ref]
            item = {"id": alias, "type": "resistor"}
            if "value" in fields:
                item["value"] = part["value"]
            if "links" in fields:
                endpoints = []
                for number in ("1", "2"):
                    net = part["pins"][number]
                    if not net.strip():
                        endpoints.append(None)
                        continue
                    name = names.setdefault(net, f"L{len(names)+1}")
                    endpoints.append(name)
                    if "roles" in fields and net in self.policy["roles"]:
                        roles[name] = self.policy["roles"][net]
                item["links"] = endpoints
            candidates.append(item)
        public = {
            "ticket": self.ticket,
            "task": dict(task),
            "candidates": candidates,
            "can_ask": [
                f for f in FIELDS if f not in fields and (f != "roles" or "links" in fields)
            ],
        }
        if "roles" in fields:
            public["roles"] = roles
        return public
