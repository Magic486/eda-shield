"""Capture the HTTP body on a local socket. Never use real credentials or a live service."""

from __future__ import annotations

import http.client
import os
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from types import SimpleNamespace
from unittest.mock import patch

from eda_shield.common import Stop, canonical, load, parse
from eda_shield.examples import sample
from eda_shield.model import (
    ENDPOINT,
    HOST,
    decode_reply,
    exchange,
    make_proposal,
    request_bytes,
    request_hash,
)
from eda_shield.review import supplement
from eda_shield.workspace import Job


def answer(action="select", ids=("D1", "D2"), field="none"):
    return {"action": action, "ids": list(ids), "field": field, "reason": "样例建议"}


def response(choice):
    return canonical(
        {
            "status": "completed",
            "output": [
                {
                    "type": "message",
                    "role": "assistant",
                    "content": [{"type": "output_text", "text": canonical(choice).decode()}],
                }
            ],
        }
    )


class ModelBoundary(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.root = Path(directory).resolve()
        self.enterContext(patch.dict(os.environ, {"EDA_SHIELD_OPENAI_KEY": "fake-test-only"}))
        self.received = []
        self.reply = response(answer())
        self.status = 200
        test = self

        class Receiver(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                test.received.append(
                    (self.path, self.rfile.read(int(self.headers["Content-Length"])))
                )
                self.send_response(test.status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(test.reply)))
                self.end_headers()
                self.wfile.write(test.reply)

        server = HTTPServer(("127.0.0.1", 0), Receiver)
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join, 2)
        self.addCleanup(server.shutdown)

        def connect(host, **kwargs):
            self.assertEqual(host, HOST)
            return http.client.HTTPConnection(*server.server_address, timeout=4)

        self.enterContext(
            patch("eda_shield.model.http.client.HTTPSConnection", side_effect=connect)
        )
        self.task = sample()[0]

    def job(self, task):
        folder = self.root / task.ticket
        folder.mkdir(exist_ok=True)
        return Job(
            folder,
            SimpleNamespace(root=self.root / "project", revision=task.board["revision"]),
            task,
        )

    def send(self, task):
        job = self.job(task)
        body = request_bytes(task)
        out = job.folder / "reply.json"
        decision = exchange(job, request_hash(body), out)
        self.assertEqual(self.received[-1], (ENDPOINT, body))
        return decision, load(out)

    def test_request_preview_matches_received_bytes(self):
        self.task.board["name"] = "CLIENT_MARKER"
        self.task.board["parts"]["R4"]["id"] = "SECRET_ID"
        self.task.board["parts"]["R3"]["sku"] = "SECRET_SKU"
        self.task.board["parts"]["U9"]["pins"]["7"] = "PRIVATE_SIGNAL"
        decision, _ = self.send(self.task)
        self.assertEqual(decision.status, "ready")
        data = self.received[0][1]
        for marker in (
            "CLIENT_MARKER",
            "SECRET_ID",
            "SECRET_SKU",
            "PRIVATE_SIGNAL",
            "SENSOR_SDA",
            "fake-test-only",
            self.task.board["revision"],
            "U9",
            "R3",
            "R4",
        ):
            self.assertNotIn(marker.encode(), data)
        payload = parse(data)
        self.assertFalse(payload["store"])
        self.assertNotIn("tools", payload)
        self.assertEqual(parse(payload["input"]), self.task.preview())

    def test_hidden_lock_does_not_change_request(self):
        b = sample("locked")[0]
        self.assertEqual(request_bytes(b), request_bytes(self.task))
        decision, _ = self.send(b)
        self.assertEqual(decision.code, "PROTECTED")
        self.assertEqual(len(self.received), 1)

    def test_two_rounds(self):
        limited = sample("ask")[0]
        self.reply = response(answer("ask", [], "roles"))
        d, q = self.send(limited)
        self.assertEqual(d.status, "ask")
        self.assertNotIn("roles", parse(parse(self.received[0][1])["input"]))
        self.assertEqual(len(self.received), 1)
        enriched = supplement(limited, q, "roles", limited.board["revision"])
        self.reply = response(answer())
        final, _ = self.send(enriched)
        self.assertEqual(final.status, "ready")
        self.assertEqual(len(self.received), 2)
        self.assertIn("roles", parse(parse(self.received[1][1])["input"]))
        self.assertNotIn(b"SENSOR_SDA", self.received[1][1])

    def test_http_failure_no_echo_or_retry(self):
        self.status = 503
        self.reply = b"PRIVATE_REMOTE_BODY"
        with self.assertRaises(Stop) as first:
            self.send(self.task)
        self.assertEqual(first.exception.code, "HTTP")
        self.assertNotIn("PRIVATE_REMOTE_BODY", str(first.exception))
        with self.assertRaises(Stop):
            self.send(self.task)
        self.assertEqual(len(self.received), 1)

    def test_modified_approval_never_posts(self):
        job = self.job(self.task)
        approved = request_hash(request_bytes(self.task))
        self.task.policy["fields"].remove("roles")
        with self.assertRaises(Stop):
            exchange(job, approved, job.folder / "reply.json")
        self.assertFalse(self.received)

    def test_stale_before_send(self):
        job = self.job(self.task)
        job.scan.revision = "other"
        with self.assertRaises(Stop):
            exchange(job, request_hash(request_bytes(self.task)), self.root / "x.json")
        self.assertFalse(self.received)

    def test_reject_unknown_and_injected_arguments(self):
        for choice in (
            answer(ids=["R3"]),
            answer(ids=["D1", "D1"]),
            answer("ask", [], "path"),
            dict(answer(), tool="open"),
            answer("abstain", [], "none"),
        ):
            with self.assertRaises(Stop):
                make_proposal(self.task.preview(), choice)

    def test_reject_tools_incomplete_and_refusals(self):
        for obj in (
            {"status": "incomplete"},
            {"status": "completed", "output": []},
            {"status": "completed", "output": [{"type": "function_call"}]},
            {
                "status": "completed",
                "output": [
                    {"type": "message", "role": "assistant", "content": [{"type": "refusal"}]}
                ],
            },
        ):
            with self.assertRaises(Stop):
                decode_reply(self.task.preview(), canonical(obj))
