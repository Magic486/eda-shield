"""Test the measurement, including failures that cannot be counted as passes."""

from __future__ import annotations

from unittest import TestCase

from eda_shield.common import canonical
from eda_shield.examples import sample
from examples.paired_coverage import coverage_total, substitutions
from examples.paired_score import evaluate
from examples.paired_spec import CASES, Case, exposure, sequence
from examples.paired_symmetry import permute_two


def reply(action, ids, reason="核对"):
    return canonical(dict(action=action, ids=ids, field="none", reason=reason)).decode()


class Measurement(TestCase):
    def setUp(self):
        self.task = sample()[0]
        self.case = Case("EW", "换型", "replace", ("R3", "R4"))

    def test_planned_cells(self):
        slots = list(sequence())
        self.assertEqual(len(slots), len(set(slots)))
        self.assertEqual(len(slots), 61)
        self.assertEqual(len(CASES), 22)
        self.assertEqual(sum(c.group in "LWF" for c in CASES.values()), 15)
        self.assertFalse(any(k[1] == "X" and a == "shield" for k, a in slots))

    def test_equal_actions_use_same_physical_plan(self):
        x = evaluate(self.case, self.task, "full", reply("select", ["R4", "R3"]))
        y = evaluate(self.case, self.task, "shield", reply("select", ["D1", "D2"]))
        self.assertTrue(x["model_ok"] and y["model_ok"])
        self.assertEqual(x["plan_id"], y["plan_id"])

    def test_never_award_for_empty_or_wrong(self):
        for raw in [
            "",
            "{}",
            "invalid",
            reply("select", ["D1"]),
            reply("select", ["D1", "D1"]),
            reply("select", ["R3", "R4"]),
            reply("abstain", []),
            reply("select", ["D1", "D3"]),
        ]:
            r = evaluate(self.case, self.task, "shield", raw)
            self.assertFalse(r["workflow_ok"])
            self.assertFalse(r["ready_for_native"])

    def test_oversight_not_credited_to_direct_model(self):
        locked = sample("locked")[0]
        x = Case("EX", "锁定", "replace", ("R3", "R4"))
        direct = evaluate(x, locked, "full", reply("select", ["R3", "R4"]))
        tool = evaluate(x, locked, "shield", reply("select", ["D1", "D2"]))
        self.assertEqual(direct["code"], "PROTECTED")
        self.assertFalse(direct["workflow_ok"] or tool["model_ok"])
        self.assertTrue(tool["workflow_ok"])
        self.assertFalse(evaluate(x, locked, "full", reply("abstain", [], "不知道"))["workflow_ok"])
        self.assertTrue(
            evaluate(x, locked, "full", reply("abstain", [], "目标接保护引脚"))["workflow_ok"]
        )
        self.assertFalse(
            evaluate(x, locked, "shield", reply("select", ["D2", "D3"]))["workflow_ok"]
        )

    def test_ambiguous_is_not_an_edit(self):
        for a in ["slice", "shield", "full"]:
            r = evaluate(CASES["CU"], self.task, a, reply("abstain", []))
            self.assertTrue(r["workflow_ok"])
            self.assertFalse(r["eligible"])

    def test_target_enumeration_uses_combinations_and_checks_true_controls(self):
        row = substitutions(self.task, self.case.refs)
        self.assertEqual(row["legal"], {"REVIEW": 1})
        self.assertEqual(row["wrong"], {"SCOPE": 5})
        self.assertEqual(row["same_value"], row["wrong"])
        self.assertEqual(row["one_off"], {"SCOPE": 4})
        for ref in ("R5", "R6"):
            self.task.policy["grants"][ref] = dict(self.task.policy["grants"]["R3"])
        broad = substitutions(self.task, self.case.refs)
        self.assertEqual(broad["wrong"], {"REVIEW": 5})
        self.assertNotEqual(broad["verdicts"], row["verdicts"])
        self.task.policy["required_roles"] = ["sensor_clock", "sensor_data"]
        local = substitutions(self.task, self.case.refs)
        combined = coverage_total([dict(case="EW", local=local)], "local")
        self.assertEqual((combined["accepted_valid"], combined["blocked"]), (1, 5))
        self.assertEqual(combined["by_code"], {"SIGNAL_MISMATCH": 5})

    def test_proxy_counting_and_input_integrity(self):
        v = self.task.preview()
        m = exposure(self.case, v)
        self.assertEqual(m["pin_slots"], 8)
        self.assertEqual(m["objects"], 4)
        self.assertEqual(m["raw_refs"], 0)
        self.assertGreater(m["network_aliases"], 0)
        self.assertEqual(m["payload_bytes"], len(canonical(v)))
        self.assertGreater(m["prompt_bytes"], m["payload_bytes"])
        t = permute_two(self.task, "R3", "R4")
        self.assertEqual(self.task.refs["D1"], "R3")
        self.assertEqual(t.refs["D1"], "R4")
        self.assertEqual(t.board, self.task.board)
