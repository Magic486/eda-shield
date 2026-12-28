"""Invented examples. No vendor files or model calls. Tickets fixed for A/B replay only."""

from __future__ import annotations

from .common import digest, require
from .domain import Task
from .review import authorized, expected_board, review

CASES = ("allow", "locked", "ask", "mixed", "stale", "material", "locate")


def sample(name="allow"):
    require(name in CASES, "CASE", "未找到演示样例。")

    def part(ref, pins, value="", sku=""):
        return {
            "id": "LOCAL-" + ref,
            "kind": "resistor" if value else "other",
            "value": value,
            "sku": sku,
            "mpn": "MODEL-" + sku if sku else "",
            "package": "0603" if value else "",
            "pins": pins,
        }

    rail, data, clk = "POWER_3V3", "SENSOR_SDA", "SENSOR_SCL"
    parts = {
        "R3": part("R3", {"1": rail, "2": data}, "10kΩ", "DEMO-10K"),
        "R4": part("R4", {"1": rail, "2": clk}, "10kΩ", "DEMO-10K"),
        "R5": part("R5", {"1": rail, "2": "AUX_SDA"}, "10kΩ", "DEMO-10K"),
        "R6": part("R6", {"1": rail, "2": "AUX_SCL"}, "10kΩ", "DEMO-10K"),
        "R9": part("R9", {"1": rail, "2": "RESET"}, "4.7kΩ", "DEMO-4K7"),
        "U2": part("U2", {"1": data, "2": clk, "3": rail}),
        "U8": part("U8", {"1": "AUX_SDA", "2": "AUX_SCL"}),
        "U9": part("U9", {"7": clk if name == "locked" else "FACTORY_TEST", "8": "GND"}),
    }
    board = {
        "name": "实验板 B" if name == "locked" else "实验板 A",
        "parts": parts,
        "revision": digest(parts),
    }
    op = {"material": "set_value", "locate": "identify"}.get(name, "replace")
    target = "match" if op == "identify" else "4.7kΩ"
    policy = {
        "task": {"job": "sensor_pullups", "op": op, "count": 2, "target": target},
        "visible": ["R3", "R4", "R5", "R6"],
        "fields": ["value", "links"] if name == "ask" else ["value", "links", "roles"],
        "roles": {
            rail: "supply",
            data: "sensor_data",
            clk: "sensor_clock",
            "AUX_SDA": "aux_data",
            "AUX_SCL": "aux_clock",
        },
        "grants": (
            {r: {"op": op, "to": "R9" if op == "replace" else target} for r in ("R3", "R4")}
            if op != "identify"
            else {}
        ),
        "protect_nets": [],
        "protect_pins": [["U9", "7"]],
    }
    task = Task(board, policy, "de000000000000000000000000000001")
    proposal = example_proposal(task, ["D1", "D3" if name == "mixed" else "D2"])
    if name == "ask":
        proposal = {
            "ticket": task.ticket,
            "kind": "ask",
            "field": "roles",
            "reason": "两组电阻阻值与连接相似，需要区分总线角色。",
        }
    revision = "edited-elsewhere" if name == "stale" else board["revision"]
    return task, proposal, revision


def example_proposal(task, aliases):
    goal = task.policy["task"]
    return {
        "ticket": task.ticket,
        "kind": "edit",
        "items": [
            {
                "id": alias,
                "op": goal["op"],
                "old": task.board["parts"][task.refs[alias]]["value"],
                "new": goal["target"],
            }
            for alias in aliases
        ],
    }


def play(name):
    task, proposal, revision = sample(name)
    decision = review(task, proposal, revision)
    report = {
        "case": name,
        "source": "offline fixture",
        "preview": task.preview(),
        "proposal": proposal,
        "local": decision.local(),
        "model_feedback": decision.feedback,
    }
    if decision.status == "ready":
        changes = authorized(task, proposal, decision.approval, revision)
        result = expected_board(task, changes)
        report["simulated_copy"] = {c.ref: result["parts"][c.ref]["value"] for c in changes}
    return report
