import unittest
from copy import deepcopy

from eda_shield.common import Stop, canonical, parse
from eda_shield.domain import Task
from eda_shield.examples import example_proposal, play, sample
from eda_shield.review import authorized, expected_board, review, supplement


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.task, self.edit, self.version = sample()
        self.policy = self.task.policy
        self.parts = self.task.board["parts"]

    def reject(self, code):
        decision = review(self.task, self.edit, self.version)
        self.assertEqual(
            (decision.status, decision.code, decision.changes, decision.approval),
            ("denied", code, (), ""),
        )
        self.assertEqual(decision.feedback, {"status": "received"})

    def test_paired_boards(self):
        a, b = play("allow"), play("locked")
        self.assertEqual(canonical(a["preview"]), canonical(b["preview"]))
        self.assertEqual(a["proposal"], b["proposal"])
        self.assertEqual(a["model_feedback"], b["model_feedback"])
        self.assertEqual({"R3": "4.7kΩ", "R4": "4.7kΩ"}, a["simulated_copy"])
        self.assertEqual(b["local"]["code"], "PROTECTED")
        self.assertNotIn("simulated_copy", b)

    def test_no_private_fields(self):
        baseline = canonical(self.task.preview())
        self.task.board["name"] = "CLIENT_MARKER"
        self.parts["R3"]["id"] = "PRIVATE_ID"
        self.parts["R3"]["sku"] = "SECRET_SKU"
        self.parts["U9"]["pins"]["7"] = "HIDDEN_NET"
        self.assertEqual(canonical(self.task.preview()), baseline)
        for word in ["R3", "U9", "SENSOR_SDA", "DEMO-", self.version]:
            self.assertNotIn(word.encode(), baseline)

    def test_role_cannot_be_arbitrary_text(self):
        self.policy["roles"]["SENSOR_SDA"] = "company_C7"
        with self.assertRaises(Stop):
            self.task.preview()

    def test_value_cannot_be_comment(self):
        self.parts["R3"]["value"] = "10kΩ\ncustomer"
        self.reject("VALUE")

    def test_empty_network_does_not_form_a_connection(self):
        self.parts["R3"]["pins"]["2"] = ""
        self.parts["R4"]["pins"]["2"] = ""
        self.assertIsNone(self.task.preview()["candidates"][0]["links"][1])
        self.reject("UNKNOWN_NET")

    def test_direct_protection(self):
        self.policy["protect_nets"] = ["SENSOR_SCL"]
        self.reject("PROTECTED")

    def test_unresolved_protection(self):
        self.policy["protect_pins"] = [["U9", "0"]]
        self.reject("UNKNOWN_PIN")

    def test_repeated_object(self):
        self.edit["items"][1]["id"] = "D1"
        self.reject("REPEATED")

    def test_partial(self):
        self.edit["items"].pop()
        self.reject("COUNT")

    def test_hidden_ref(self):
        self.edit["items"][1]["id"] = "U9"
        self.reject("UNKNOWN_ALIAS")

    def test_mixed(self):
        self.edit["items"][1]["id"] = "D3"
        self.reject("SCOPE")

    def test_old_value(self):
        self.edit["items"][1]["old"] = "1kΩ"
        self.reject("OLD")

    def test_new_value(self):
        self.edit["items"][1]["new"] = "1kΩ"
        self.reject("TARGET")

    def test_operation(self):
        self.edit["items"][0]["op"] = "renumber"
        self.reject("OP")

    def test_cross_task(self):
        self.edit["ticket"] = "0" * 32
        self.reject("TICKET")

    def test_wrong_field(self):
        self.edit["items"][1]["script"] = "my.js"
        self.reject("SCHEMA")

    def test_malformed(self):
        for data in [b'{"x":1,"x":2}', b'{"x":NaN}', b'{"x":1e999}', rb'"\ud800"', b"x" * 70000]:
            with self.assertRaises(Stop):
                parse(data)

    def test_wrong_types(self):
        for value in [None, False, {}, [], 0, 1.0, "a" * 99]:
            self.edit["items"][1]["new"] = value
            self.reject("SCHEMA")

    def test_material_conflict(self):
        self.assertEqual(play("material")["local"]["code"], "MATERIAL_BOUND")

    def test_template_collision(self):
        self.parts["R9"]["sku"] = self.parts["R3"]["sku"]
        self.reject("MATERIAL")

    def test_template_package(self):
        self.parts["R9"]["package"] = "0402"
        self.reject("PACKAGE")

    def test_changed_file(self):
        self.version = "NEW"
        self.reject("STALE")

    def test_approval_rechecked(self):
        d = review(self.task, self.edit, self.version)
        for token in ["", "ok", None]:
            with self.assertRaises(Stop):
                authorized(self.task, self.edit, token, self.version)
        self.policy["fields"].remove("roles")
        with self.assertRaises(Stop):
            authorized(self.task, self.edit, d.approval, self.version)

    def test_approval_bound_to_local_board(self):
        token = review(self.task, self.edit, self.version).approval
        self.parts["U9"]["pins"]["7"] = "ELSEWHERE"
        with self.assertRaises(Stop):
            authorized(self.task, self.edit, token, self.version)

    def test_approval_bound_to_reply(self):
        token = review(self.task, self.edit, self.version).approval
        self.edit["reason"] = "different"
        with self.assertRaises(Stop):
            authorized(self.task, self.edit, token, self.version)

    def test_ask_is_no_write_and_requires_new_review(self):
        task, proposal, version = sample("ask")
        self.assertNotIn("roles", task.preview())
        self.assertEqual(review(task, proposal, version).status, "ask")
        with self.assertRaises(Stop):
            authorized(task, proposal, "", version)
        with self.assertRaises(Stop):
            supplement(task, proposal, "value", version)
        updated = supplement(task, proposal, "roles", version)
        self.assertNotIn("roles", task.preview())
        self.assertIn("roles", updated.preview())
        self.assertEqual(review(updated, proposal, version).code, "TICKET")
        self.assertEqual(
            review(updated, example_proposal(updated, ["D1", "D2"]), version).status, "ready"
        )

    def test_no_arbitrary_extra_request(self):
        task, proposal, version = sample("ask")
        proposal["field"] = "everything"
        self.assertEqual(review(task, proposal, version).code, "ASK_SCOPE")

    def test_read_only(self):
        task, proposal, version = sample("locate")
        self.assertEqual(review(task, proposal, version).status, "read")
        with self.assertRaises(Stop):
            authorized(task, proposal, "", version)

    def test_new_copy_only(self):
        original = deepcopy(self.task.board)
        d = review(self.task, self.edit, self.version)
        changes = authorized(self.task, self.edit, d.approval, self.version)
        result = expected_board(self.task, changes)
        self.assertEqual(original, self.task.board)
        for ref in ("R3", "R4"):
            self.assertEqual(result["parts"][ref]["sku"], "DEMO-4K7")
            self.assertEqual(result["parts"][ref]["pins"], self.parts[ref]["pins"])

    def test_collision(self):
        self.policy["task"].update(op="renumber", target="assigned")
        for grant in self.policy["grants"].values():
            grant.update(op="renumber", to="R100")
        self.edit = example_proposal(self.task, ["D1", "D2"])
        self.reject("COLLISION")
        self.policy["grants"]["R4"]["to"] = "R5"
        self.reject("COLLISION")
