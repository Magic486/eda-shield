"""Offline consistency checks against the released, public comparison records."""

from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from eda_shield.common import Stop, digest, load
from eda_shield.examples import sample
from examples.paired_boundary import confirm_stop
from examples.paired_csv import FIELDS, lines
from examples.paired_followup import paired_fine, recovery_rows
from examples.paired_metrics import aggregate
from examples.paired_replay import (
    ROOT,
    check_original,
    check_receipt,
    check_rows,
    verify,
    verify_protocol,
)
from examples.paired_report import create
from examples.transfer_replay import selection, verify_transfer


class NegativeDeliveryTests(TestCase):
    def test_boundary_never_attempts_delivery_if_initial_review_is_ready(self):
        task, proposal, version = sample()
        scan = SimpleNamespace(revision=version)
        with patch("examples.paired_boundary.deliver") as call:
            with self.assertRaises(Stop) as e:
                confirm_stop(scan, task, proposal, "", "PROTECTED")
            self.assertEqual(e.exception.code, "BOUNDARY")
            call.assert_not_called()

    def test_boundary_needs_the_specific_stop_not_just_any_error(self):
        task, proposal, version = sample()
        scan = SimpleNamespace(revision=version)
        proposal["ticket"] = "1" * 32 if task.ticket != "1" * 32 else "2" * 32
        with patch("examples.paired_boundary.deliver", side_effect=Stop("SCOPE", "wrong cause")):
            with self.assertRaises(Stop) as e:
                confirm_stop(scan, task, proposal, "", "TICKET")
            self.assertEqual(e.exception.code, "BOUNDARY")


class PublishedComparison(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.records = load(ROOT / "answers.json", 2_000_000)
        cls.doc = load(ROOT / "observations.json", 5_000_000)
        cls.protocol = load(ROOT / "protocol.json", 1_000_000)
        cls.extra = load(ROOT / "followup.json", 4_000_000)

    def test_replay_without_network_or_editor(self):
        with redirect_stdout(StringIO()):
            verify()
            verify_transfer()
        self.assertEqual(len(self.records), 61)
        self.assertEqual(len(self.doc["rows"]), 66)

    def test_tampering_with_prompt_or_response(self):
        data = deepcopy(self.protocol)
        data["calls"][0]["sha256"] = "0" * 64
        with self.assertRaises(Stop):
            verify_protocol(data, self.records)
        altered = deepcopy(self.records)
        altered["CL-full"]["answer"] = altered["CL-slice"]["answer"].replace("R1", "R199")
        with self.assertRaises(AssertionError):
            check_rows(self.doc["rows"], altered, self.doc["native"], self.doc["replication"], True)

    def test_no_unverified_native_credit(self):
        r = next(x for x in self.doc["rows"] if x.get("native_pass"))
        k = r["run"]
        ans = self.records[k]["answer"]
        receipt = self.doc["native"][k]
        self.assertTrue(check_receipt(receipt, r, ans))
        for field, value in (
            ("reopened", False),
            ("original_unchanged", False),
            ("checks", {"pins": 1}),
            ("plan_id", "wrong"),
            ("changed_files", ["fake.esch2", "other.epcb2"]),
        ):
            with self.subTest(field=field), self.assertRaises((AssertionError, KeyError)):
                check_receipt({**receipt, field: value}, r, ans)
        with self.assertRaises(AssertionError):
            check_rows(self.doc["rows"], self.records, {}, {}, True)

    def test_invalid_usage_or_misclassified_attempt_is_rejected(self):
        rec = deepcopy(self.records)
        item = rec["CL-full"]
        item["attempts"][-1]["error"] = "HTTP_429"
        with self.assertRaises(AssertionError):
            verify_protocol(self.protocol, rec)
        item["attempts"][-1]["error"] = ""
        item["usage"]["cached_input_tokens"] = item["usage"]["input_tokens"] + 1
        with self.assertRaises(AssertionError):
            verify_protocol(self.protocol, rec)

    def test_frozen_results_exclude_receipt_flags_but_include_local_decisions(self):
        original = load(ROOT / "original-engine.json")
        changed = deepcopy(self.doc)
        changed["rows"][0]["retest_pass"] = False
        check_original(original, changed, self.extra, self.records)
        changed["rows"][0]["code"] = "DENIED"
        with self.assertRaises(AssertionError):
            check_original(original, changed, self.extra, self.records)

    def test_correlated_pairs_and_no_replay_double_charge(self):
        totals = aggregate(self.doc["rows"], self.records)
        self.assertEqual(sum(g["calls"] for g in totals["usage"].values()), 61)
        self.assertEqual(sum(r["reused"] for r in self.doc["rows"]), 5)
        self.assertFalse(any(s.endswith("X") for s in totals["matched_usage_tasks"]))
        pairs = totals["pairs"]["full_vs_shield"]["eligible"]
        self.assertEqual(pairs["n"] + len(pairs["missing"]), 15)
        for side in ("left", "right"):
            v = pairs[side]
            self.assertLessEqual(v["delivered_first"], v["delivered_including_retest"])
            self.assertLessEqual(v["delivered_including_retest"], v["right_workflow"])

    def test_posthoc_cannot_replace_a_received_answer(self):
        primary = self.doc["rows"]
        valid = next(r for r in primary if r["answered"])
        with self.assertRaises(AssertionError):
            list(recovery_rows(primary, [valid]))
        recovered = list(recovery_rows(primary, self.extra["secondary"]["rows"]))
        self.assertEqual(len(recovered), len(primary))
        for x, y in zip(primary, recovered, strict=True):
            if x["answered"]:
                self.assertIs(x, y)
        fine = self.extra["refined"]["rows"]
        self.assertEqual(paired_fine(primary, fine), self.extra["fine_pairs"])

    def test_eligibility_not_inferred_from_only_one_channel(self):
        def resistor(net):
            return dict(kind="resistor", value="5.1kΩ", pins={"1": net, "2": "GND"})

        a, b = resistor("CC1"), resistor("usb_CC_2")
        self.assertEqual(selection({"R1": a}), [])
        self.assertEqual(selection({"R1": a, "R2": b}), ["R1", "R2"])
        self.assertEqual(selection({"R1": a, "R2": b, "R3": b}), [])
        self.assertEqual(selection({"R1": a, "R2": resistor("LED_CC2")}), [])

    def test_csv_has_no_double_counted_model_usage(self):
        rows = list(lines(ROOT))
        self.assertEqual(
            len(rows),
            66 + sum(len(self.extra[k]["rows"]) for k in ("refined", "secondary", "ablation")),
        )
        self.assertTrue(all(len(r) == len(FIELDS) for r in rows))
        main = [r for r in rows if r[0] == "主试验"]
        self.assertEqual(len(main), 66)
        self.assertEqual(
            sum(int(r[FIELDS.index("输入Token")] or 0) for r in main),
            sum((r["usage"] or {}).get("input_tokens", 0) for r in self.records.values()),
        )

    def test_fields_when_every_arm_delivered_the_same_task(self):
        rows = self.doc["rows"]
        by_arm = {
            arm: {
                r["name"]: r["exposure"]
                for r in rows
                if r["arm"] == arm
                and r["eligible"]
                and r["workflow_ok"]
                and (not r["write"] or r.get("native_pass"))
            }
            for arm in ("full", "slice", "shield")
        }
        shared = set.intersection(*(set(v) for v in by_arm.values()))
        self.assertEqual(shared, set("EL CL CW RL PL PW IL".split()))
        for field, expected in (
            ("connected", [826, 134, 134]),
            ("prompt_bytes", [34577, 12113, 16146]),
        ):
            self.assertEqual([sum(v[k][field] for k in shared) for v in by_arm.values()], expected)

    def test_same_judgments_under_frozen_engine(self):
        independent = load(ROOT / "original-engine.json")
        stripped = [
            {
                k: v
                for k, v in r.items()
                if k not in {"native_pass", "retest_pass", "answered", "attempted"}
            }
            for r in self.doc["rows"]
        ]
        self.assertEqual(independent["primary_score_digest"], digest(stripped))
        self.assertEqual(independent["primary_records"], 61)
        self.assertEqual(
            independent["selection_verdicts_digest"],
            digest([r["broad"]["verdicts"] for r in self.extra["combinations"]]),
        )
        self.assertEqual(independent["fault_digest"], digest(self.doc["faults"]))

    def test_csv_has_distinct_copy_and_exposure_fields(self):
        for fields in lines(ROOT):
            row = dict(zip(FIELDS, fields, strict=True))
            self.assertGreaterEqual(row["引脚总数"], row["已连接引脚"])
            if row["输入"] == "局部授权":
                self.assertGreater(row["匿名网络数"], 0)
                self.assertEqual(row["原网名数"] + row["原位号数"], 0)
            if row["写回复测"] == "PASS":
                self.assertNotEqual(row["实际写回首次"], "PASS")
                self.assertIsNone(row["首次改后快照摘要"])
                self.assertTrue(row["复测改后快照摘要"])
                self.assertEqual(row["复测原工程未变"], "是")

    def test_report_is_local_and_does_not_overwrite(self):
        with TemporaryDirectory() as tmp, redirect_stdout(StringIO()):
            out = Path(tmp) / "report.html"
            create(ROOT, out)
            text = out.read_text("utf8")
            self.assertNotIn("%%LEDGER%%", text)
            self.assertNotIn("<script src", text)
            self.assertIn("把整板留在本机", text)
            self.assertEqual(text.count("</script>"), 2)
            with self.assertRaises(FileExistsError):
                create(ROOT, out)
