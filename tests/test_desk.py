"""Exercise the local UI controller and its actual HTTP transport without external services."""

from __future__ import annotations

import json
import unittest
from http.client import HTTPConnection
from threading import Thread

from eda_shield.common import Stop, canonical
from eda_shield.desk import Desk
from eda_shield.examples import sample
from eda_shield.intent import classify, select
from eda_shield.server import Server


class MockEncoder:
    def scores(self, texts):
        return [
            (
                {"sensor_pullups": 0.9, "unknown": 0.1}
                if texts[0] == "sensor"
                else {"sensor_pullups": 0.651, "usb_series": 0.643}
            )
        ]


class ControllerTests(unittest.TestCase):
    def setUp(self):
        self.desk = Desk(encoder=MockEncoder())

    def dispatch(self, op, **data):
        return self.desk.dispatch({"op": op, "sequence": self.desk.sequence, **data})

    def test_switch_requires_a_new_decision(self):
        a = self.dispatch("state")
        b = self.dispatch("sample", case="locked")
        self.assertEqual(a["wire"], b["wire"])
        self.assertNotEqual(a["locks"], b["locks"])
        with self.assertRaises(Stop):
            self.desk.dispatch(
                {
                    "op": "approve",
                    "sequence": a["sequence"],
                    "confirmed": True,
                    "receipt": a["decision"]["approval"],
                }
            )
        with self.assertRaises(Stop):
            self.dispatch("approve", confirmed=True, receipt=a["decision"]["approval"])
        self.assertIsNone(self.desk.run)

    def test_no_approval_before_explicit_consent(self):
        current = self.dispatch("state")
        with self.assertRaises(Stop):
            self.dispatch("approve", confirmed=False, receipt=current["decision"]["approval"])
        result = self.dispatch("approve", confirmed=True, receipt=current["decision"]["approval"])
        self.assertEqual(result["result"]["status"], "simulated")
        self.assertFalse(result["can_apply"])
        with self.assertRaises(Stop):
            self.dispatch("approve", confirmed=True, receipt=current["decision"]["approval"])

    def test_request_and_consent(self):
        a = self.dispatch("sample", case="ask")
        self.assertNotIn("roles", a["public"])
        new = self.dispatch("extend", field="roles")
        self.assertIn("roles", new["public"])
        self.assertNotEqual(a["public"]["ticket"], new["public"]["ticket"])
        self.assertTrue(new["can_apply"])

    def test_request_and_denial(self):
        self.dispatch("sample", case="ask")
        self.assertFalse(self.dispatch("cancel")["can_apply"])
        with self.assertRaises(Stop):
            self.dispatch("extend", field="roles")

    def test_read_does_not_mean_write(self):
        result = self.dispatch(
            "scope",
            fields=["value", "links", "roles"],
            editable=["R3"],
            visible=["R3", "R4", "R5", "R6"],
        )
        self.assertEqual(result["decision"]["code"], "SCOPE")
        self.assertEqual(result["public"]["candidates"][1]["id"], "D2")
        self.assertFalse(result["can_apply"])

    def test_cannot_expand_grants(self):
        with self.assertRaises(Stop):
            self.dispatch("scope", fields=["value"], editable=["R5"], visible=["R3", "R5"])

    def test_import_enforced(self):
        suggestion = self.dispatch("state")["reply"]
        suggestion["items"][0]["id"] = "D4"
        result = self.dispatch("import", text=json.dumps(suggestion))
        self.assertEqual(result["decision"]["code"], "SCOPE")

    def test_uncertain_replaces_existing_plan(self):
        self.assertTrue(self.dispatch("infer", text="sensor")["can_apply"])
        self.assertFalse(self.dispatch("infer", text="other")["can_apply"])

    def test_unknown_task_category(self):
        self.assertEqual(classify({"sensor_pullups": 0.74, "usb_series": 0.72}), "unknown")
        self.assertEqual(classify({"enable_pullup": 0.6, "cc_pulldowns": 0.52}), "unknown")

    def test_hide_fields(self):
        view = sample("ask")[0].preview()
        self.assertEqual(select(view, "sensor_pullups")["field"], "roles")
        with self.assertRaises(Stop):
            select(view, "enable_pullup")

    def test_sort_invariant(self):
        view = sample()[0].preview()
        view["candidates"].reverse()
        choice = select(view, "sensor_pullups")
        self.assertEqual([item["id"] for item in choice["items"]], ["D1", "D2"])

    def test_not_unique(self):
        view = sample()[0].preview()
        view["roles"]["L4"] = "sensor_data"
        with self.assertRaises(Stop):
            select(view, "sensor_pullups")


class HTTPTests(unittest.TestCase):
    def setUp(self):
        self.server = Server(Desk())
        runner = Thread(
            target=self.server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True
        )
        runner.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(runner.join, 2)
        self.addCleanup(self.server.shutdown)

    def post(self, override):
        headers = {
            "Content-Type": "application/json",
            "Origin": self.server.origin,
            "X-Desk-Key": self.server.key,
        }
        headers.update(override)
        http = HTTPConnection(*self.server.server_address, timeout=3)
        self.addCleanup(http.close)
        http.request("POST", "/api", body=canonical({"op": "state"}), headers=headers)
        response = http.getresponse()
        return response.status, response.read()

    def test_request_origin_and_token(self):
        for extra in (
            {"Origin": "https://example.org"},
            {"X-Desk-Key": "wrong"},
            {"Host": "example.org"},
            {"Content-Type": "text/plain"},
        ):
            self.assertEqual(self.post(extra), (403, b""))
        status, body = self.post({})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["case"], "allow")

    def test_does_not_serve_files(self):
        for path in ["/../private/data", "/api", "/session.private.json", "/docs/README.md"]:
            conn = HTTPConnection(*self.server.server_address, timeout=3)
            conn.request("GET", path)
            response = conn.getresponse()
            self.assertEqual(response.status, 404)
            conn.close()
