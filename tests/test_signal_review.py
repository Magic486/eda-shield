from __future__ import annotations

from copy import deepcopy
from unittest import TestCase

from eda_shield.common import Stop, canonical
from eda_shield.domain import Task
from eda_shield.examples import example_proposal, sample
from eda_shield.intent import select
from eda_shield.review import authorized, review


class SignalReview(TestCase):
    def setUp(self):
        self.task, self.proposal, self.rev = sample()
        self.scope = self.task.policy
        self.baseline = self.task.preview()
        self.before = review(self.task, self.proposal, self.rev)
        self.scope["required_roles"] = ["sensor_clock", "sensor_data"]

    def test_local_only_and_new_approval(self):
        self.assertEqual(self.task.preview(), self.baseline)
        d = review(self.task, self.proposal, self.rev)
        self.assertEqual(d.code, "REVIEW")
        self.assertNotEqual(self.before.approval, d.approval)
        with self.assertRaises(Stop):
            authorized(self.task, self.proposal, self.before.approval, self.rev)
        self.assertEqual(len(authorized(self.task, self.proposal, d.approval, self.rev)), 2)

    def test_visible_authorized_but_wrong(self):
        self.scope["grants"]["R5"] = deepcopy(self.scope["grants"]["R3"])
        q = example_proposal(self.task, ["D2", "D3"])
        d = review(self.task, q, self.rev)
        self.assertEqual((d.code, d.changes, d.approval), ("SIGNAL_MISMATCH", (), ""))
        self.assertEqual(d.feedback, {"status": "received"})
        del self.scope["required_roles"]
        self.assertEqual(review(self.task, q, self.rev).code, "REVIEW")

    def test_requirements_do_not_enable_role_sharing(self):
        self.scope["fields"].remove("roles")
        self.assertNotIn("sensor_clock", canonical(self.task.preview()).decode())
        self.assertEqual(review(self.task, self.proposal, self.rev).code, "REVIEW")

    def test_multiple_candidates_never_guessed(self):
        self.scope["roles"]["AUX_SDA"] = "sensor_data"
        self.assertEqual(review(self.task, self.proposal, self.rev).code, "SIGNAL_AMBIGUOUS")

    def test_two_requirements_on_one_component(self):
        self.scope["required_roles"] = ["sensor_clock", "aux_clock"]
        for net in self.scope["roles"]:
            if self.scope["roles"][net] == "aux_clock":
                self.scope["roles"][net] = "other"
        self.task.board["parts"]["R4"]["pins"]["1"] = "LOCAL_ONLY"
        self.scope["roles"]["LOCAL_ONLY"] = "aux_clock"
        self.assertEqual(review(self.task, self.proposal, self.rev).code, "SIGNAL_AMBIGUOUS")

    def test_bad_policy_and_non_vocabulary_labels(self):
        for labels in (
            ["sensor_clock"],
            [],
            None,
            ["sensor_data", "other"],
            ["sensor_data", "sensor_data"],
            ["sensor_clock", "client_request"],
        ):
            with self.subTest(labels=labels):
                self.scope["required_roles"] = labels
                with self.assertRaises(Stop):
                    Task(self.task.board, self.scope, self.task.ticket)

    def test_specific_channels_still_match_generic_pair(self):
        self.scope["roles"] = {
            k: {
                "sensor_clock": "cc_channel_one",
                "sensor_data": "cc_channel_two",
                "supply": "ground",
            }.get(v, v)
            for k, v in self.scope["roles"].items()
        }
        self.scope["required_roles"] = ["cc_channel_one", "cc_channel_two"]
        self.scope["task"]["job"] = "cc_pulldowns"
        proposal = select(self.task.preview(), "cc_pulldowns")
        self.assertEqual(review(self.task, proposal, self.rev).code, "REVIEW")

    def test_support_more_precise_supply_and_private_pin_roles(self):
        self.scope["roles"].update(
            POWER_3V3="supply_3v3", AUX_SDA="pairing_signal", AUX_SCL="indicator"
        )
        selection = select(self.task.preview(), "sensor_pullups")
        self.assertEqual(review(self.task, selection, self.rev).code, "REVIEW")
        self.scope["roles"].update(POWER_3V3="battery_supply", AUX_SDA="battery_sense")
        self.assertNotIn("POWER_3V3", canonical(self.task.preview()).decode())
        self.assertEqual(review(self.task, self.proposal, self.rev).code, "REVIEW")
        self.scope["fields"].remove("roles")
        self.assertNotIn("battery_supply", canonical(self.task.preview()).decode())
        self.assertNotIn("battery_sense", canonical(self.task.preview()).decode())
