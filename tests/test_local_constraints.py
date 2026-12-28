"""Local circuit conditions must be additive, private and bound to approval."""

from copy import deepcopy
from unittest import TestCase

from eda_shield.common import Stop, canonical
from eda_shield.domain import Task
from eda_shield.examples import example_proposal, sample
from eda_shield.model import request_bytes
from eda_shield.review import authorized, review


class LocalConditions(TestCase):
    def setUp(self):
        self.task, self.prop, self.rev = sample()
        self.pol = self.task.policy
        self.parts = self.task.board["parts"]
        for ref in ("R5", "R6"):
            self.pol["grants"][ref] = deepcopy(self.pol["grants"]["R3"])
        self.wrong = example_proposal(self.task, ["D1", "D3"])

    def result(self, proposal=None):
        return review(self.task, proposal or self.prop, self.rev)

    def test_privacy_and_approval(self):
        old = self.result()
        wire = request_bytes(self.task)
        preview = canonical(self.task.preview())
        self.pol.update(required_values=["10kΩ", "10kΩ"], chain_ends=["SENSOR_SCL", "SENSOR_SDA"])
        self.assertEqual(request_bytes(self.task), wire)
        self.assertEqual(canonical(self.task.preview()), preview)
        self.assertNotIn(b"SENSOR_SCL", wire)
        self.assertEqual(self.result().code, "REVIEW")
        self.assertNotEqual(self.result().approval, old.approval)
        with self.assertRaises(Stop):
            authorized(self.task, self.prop, old.approval, self.rev)

    def test_same_values_cannot_distinguish_branches(self):
        self.pol["required_values"] = ["10kΩ", "10kΩ"]
        self.assertEqual(self.result(self.wrong).code, "REVIEW")
        self.pol["chain_ends"] = ["SENSOR_SDA", "SENSOR_SCL"]
        denied = self.result(self.wrong)
        self.assertEqual((denied.code, denied.approval, denied.changes), ("CHAIN_MISMATCH", "", ()))
        self.assertEqual(denied.feedback, {"status": "received"})
        self.assertEqual(self.result().code, "REVIEW")

    def test_equal_paths_in_any_order(self):
        self.pol["chain_ends"] = ["SENSOR_SCL", "SENSOR_SDA"]
        self.parts["R4"]["pins"] = {"1": "SENSOR_SCL", "2": "POWER_3V3"}
        self.prop["items"].reverse()
        self.assertEqual(self.result().code, "REVIEW")
        self.pol["chain_ends"].reverse()
        self.assertEqual(self.result().code, "REVIEW")

    def test_not_disconnected_or_parallel(self):
        self.pol["chain_ends"] = ["SENSOR_SCL", "SENSOR_SDA"]
        self.parts["R4"]["pins"]["1"] = "AUX_SDA"
        self.assertEqual(self.result().code, "CHAIN_MISMATCH")
        self.parts["R4"]["pins"] = dict(self.parts["R3"]["pins"])
        self.assertEqual(self.result().code, "CHAIN_MISMATCH")

    def test_values_are_exact_multiset_and_include_multiplicity(self):
        self.parts["R4"]["value"] = "6.8kΩ"
        self.prop = example_proposal(self.task, ["D2", "D1"])
        self.pol["required_values"] = ["10kΩ", "6.8kΩ"]
        self.assertEqual(self.result().code, "REVIEW")
        self.pol["required_values"][1] = "10kΩ"
        self.assertEqual(self.result().code, "VALUE_MISMATCH")
        self.pol["required_values"] = ["4.7kΩ"] * 2
        self.assertEqual(self.result().code, "VALUE_MISMATCH")

    def test_conditions_combine_and_do_not_override_protection(self):
        self.pol.update(required_values=["10kΩ", "10kΩ"], chain_ends=["SENSOR_SCL", "SENSOR_SDA"])
        self.pol["required_roles"] = ["aux_clock", "aux_data"]
        self.assertEqual(self.result().code, "SIGNAL_MISMATCH")
        self.pol["required_roles"] = ["sensor_clock", "sensor_data"]
        self.assertEqual(self.result().code, "REVIEW")
        self.pol["protect_nets"] = ["POWER_3V3"]
        self.assertEqual(self.result().code, "PROTECTED")

    def test_malformed_constraints_fail_closed(self):
        for k, cases in [
            ("required_values", [[], "10kΩ", None, ["10kΩ"], ["10kΩ", "10k"], [1, "10kΩ"]]),
            (
                "chain_ends",
                [[], "POWER_3V3", None, ["SENSOR_SCL"], ["AUX_SDA"] * 2, ["AUX_SDA", "invalid"]],
            ),
        ]:
            for value in cases:
                with self.subTest(field=k, value=value), self.assertRaises(Stop):
                    Task(self.task.board, {**self.pol, k: value}, self.task.ticket)

    def test_even_a_unique_path_can_be_misconfigured(self):
        self.pol["chain_ends"] = ["SENSOR_SDA", "AUX_SDA"]
        self.assertEqual(self.result().code, "CHAIN_MISMATCH")
        self.assertEqual(self.result(self.wrong).code, "REVIEW")
