"""Synthetic CLI contract, including disk races and failed persistence.

The separate real_pair and real_ch340 examples exercise the installed EDA.
"""

from __future__ import annotations

import unittest
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from eda_shield.audit import board_from, normalize, unpack_bom
from eda_shield.common import Stop, canonical, load, save
from eda_shield.domain import Task
from eda_shield.examples import example_proposal
from eda_shield.project import inventory, read_page
from eda_shield.review import review
from eda_shield.workspace import Job, prepare

HEADER = "No.\tQuantity\tDesignator\tValue\tSupplier Part\tManufacturer Part\tFootprint\n"
LINE = "1\t2\tR1,R2\t5.1kΩ\tTEST-51\tTEST-51-M\tR0402\n"
PAGE_ID = "ab" * 8


def raw_views(after=False):
    parts, net = {}, {}
    for number in ("1", "2"):
        ref = "R101" if after and number == "1" else "R" + number
        uid = "local-" + number
        props = {
            "Value": "5.1kΩ",
            "Supplier Part": "TEST-51",
            "Manufacturer Part": "TEST-51-M",
            "Unique ID": uid,
            "Designator": ref,
            "Footprint": "test-fp",
            "Device": "test-device",
            "FootprintName": "R0402",
            "Symbol": "test-symbol",
        }
        net[uid] = {
            "props": dict(props),
            "pinInfoMap": {
                "1": {"number": "1", "net": "CC" + number},
                "2": {"number": "2", "net": "GND"},
            },
        }
        parts[ref] = {
            "properties": dict(props),
            "designator": ref,
            "primitiveId": "part" + number,
            "pins": [{"pinNumber": i, "pinId": "pin" + i} for i in ("1", "2")],
        }
    return {
        "net": {"projectId": "volatile", "components": net, "netClass": {}},
        "parts": parts,
        "bom": HEADER + (LINE.replace("R1,R2", "R2,R101") if after else LINE),
    }


def fake_project(root):
    root.mkdir()
    page = root / "sch" / "First" / "P1.esch2"
    page.parent.mkdir(parents=True)
    save(
        root / "sample.eprj3",
        {
            "profile": {
                "sheets": {PAGE_ID: {"title": "P1", "uuid": PAGE_ID, "schematic_uuid": "one"}},
                "schematics": {"one": {"name": "First"}},
            }
        },
    )
    rows = [
        ({"type": "DOCHEAD"}, {"docType": "SCH_PAGE", "uuid": PAGE_ID}),
        ({"type": "ATTR"}, {"key": "Designator", "value": "R1", "parentId": "part1"}),
        ({"type": "ATTR"}, {"key": "Designator", "value": "R2", "parentId": "part2"}),
    ]
    page.write_bytes(b"|\n".join(canonical(k) + b"||" + canonical(v) for k, v in rows))
    (root / "PCB.epcb2").write_text("board")
    return page


def policy():
    return {
        "visible": ["R1"],
        "fields": ["value", "links"],
        "roles": {},
        "grants": {"R1": {"op": "renumber", "to": "R101"}},
        "protect_pins": [],
        "protect_nets": ["CC2"],
        "task": {"job": "selected", "count": 1, "op": "renumber", "target": "assigned"},
    }


class Native(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name).resolve()
        self.source = self.path / "original"
        self.out = self.path / "out"
        self.work = self.path / "local"
        self.page = fake_project(self.source)
        self.baseline = inventory(self.source)
        self.diagnostics = {"mode": "OFFLINE", "format": {"error": 0}}
        self.fault = ""
        self.operations = []
        self.enterContext(patch("eda_shield.native.preflight", return_value=self.diagnostics))
        self.enterContext(patch("eda_shield.native.session", self.session))

    @contextmanager
    def session(self, page):
        self.assertNotEqual(page.manifest.parent, self.source)
        test = self

        class Client:
            def read(self):
                changed = "R101" in page.refs
                data = raw_views(changed)
                if changed:
                    if test.fault == "net":
                        data["net"]["components"]["local-2"]["pinInfoMap"]["1"]["net"] = "OTHER"
                    if test.fault == "rule":
                        data["net"]["netClass"] = {"extra": True}
                    if test.fault == "bom":
                        data["bom"] = data["bom"].replace("TEST-51", "OLD")
                    if test.fault == "position":
                        data["parts"]["R2"]["x"] = 123
                    if test.fault == "stale":
                        (test.source / "PCB.epcb2").write_text("operator change")
                    if test.fault == "extra":
                        (page.manifest.parent / "PCB.epcb2").write_text("edited board")
                return data

            def write(self, operations):
                test.operations.extend(operations)
                if test.fault == "persist":
                    raise Stop("PERSIST", "保存中断")
                if test.fault == "noop":
                    return
                page.file.write_bytes(page.file.read_bytes().replace(b'"R1"', b'"R101"'))

        yield Client()

    def job(self):
        prepare(self.source, policy(), self.work)
        job = Job.open(self.work)
        proposal = example_proposal(job.task, ["D1"])
        return job, proposal, job.review(proposal).approval

    def excluded_snapshot(self):
        snapshot = normalize(raw_views())
        snapshot["parts"]["R2"]["properties"]["Add into BOM"] = "no"
        snapshot["net"]["components"]["local-2"]["props"]["Add into BOM"] = "no"
        del snapshot["bom"]["R2"]
        return snapshot

    def test_confirmed_non_bom_pins_still_protect(self):
        board = board_from(self.excluded_snapshot(), read_page(self.source), "v1")
        self.assertEqual(board["parts"]["R2"]["kind"], "excluded")
        config = policy()
        config["protect_pins"] = [["R2", "2"]]
        task = Task(board, config, "a" * 32)
        decision = review(task, example_proposal(task, ["D1"]), "v1")
        self.assertEqual(decision.code, "PROTECTED")
        config["visible"].append("R2")
        with self.assertRaises(Stop) as caught:
            Task(board, config, "a" * 32)
        self.assertEqual(caught.exception.code, "TYPE")

    def test_bom_flags_and_exact_coverage(self):
        for a, b, in_bom in [
            (None, None, False),
            ("no", "yes", False),
            ("no", None, False),
            ("yes", "yes", False),
            ("no", "no", True),
            ("maybe", "maybe", True),
        ]:
            with self.subTest(source=a, net=b, present=in_bom):
                snapshot = normalize(raw_views())
                snapshot["parts"]["R2"]["properties"]["Add into BOM"] = a
                snapshot["net"]["components"]["local-2"]["props"]["Add into BOM"] = b
                if not in_bom:
                    del snapshot["bom"]["R2"]
                with self.assertRaises(Stop) as caught:
                    board_from(snapshot, read_page(self.source), "v1")
                self.assertEqual(caught.exception.code, "COVERAGE")
        snapshot = self.excluded_snapshot()
        snapshot["bom"]["R7"] = dict(snapshot["bom"]["R1"])
        with self.assertRaises(Stop) as caught:
            board_from(snapshot, read_page(self.source), "v1")
        self.assertEqual(caught.exception.code, "COVERAGE")

    def test_excluded_parts_still_need_consistent_fields(self):
        snapshot = self.excluded_snapshot()
        snapshot["parts"]["R2"]["properties"]["Supplier Part"] = "CHANGED"
        with self.assertRaises(Stop) as caught:
            board_from(snapshot, read_page(self.source), "v1")
        self.assertEqual(caught.exception.code, "BOM_SOURCE")

    def test_real_workflow_with_fake_bridge(self):
        job, proposal, token = self.job()
        report = job.apply(proposal, token, self.out)
        self.assertEqual(inventory(self.source), self.baseline)
        self.assertEqual(read_page(self.out / "project").refs, {"R101": "part1", "R2": "part2"})
        self.assertEqual(report["checks"]["pins"], 4)
        self.assertEqual(self.operations[0]["number"], "R101")
        self.assertEqual(load(self.out / "report.private.json"), report)
        with self.assertRaises(Stop):
            Job.open(self.work)
        with self.assertRaises(Stop):
            job.apply(proposal, token, self.path / "another")
        self.assertEqual(len(self.operations), 1)

    def test_stale_before_open(self):
        self.job()
        self.page.write_text("new")
        with self.assertRaises(Stop) as caught:
            Job.open(self.work)
        self.assertEqual(caught.exception.code, "STALE")
        self.assertFalse(self.operations)

    def test_preview_tampering(self):
        self.job()
        (self.work / "preview.json").write_text("{}")
        with self.assertRaises(Stop) as caught:
            Job.open(self.work)
        self.assertEqual(caught.exception.code, "CHANGED")

    def test_refuse_output_in_input_and_in_session(self):
        job, proposal, token = self.job()
        for path in (self.source / "out", self.work / "out", self.source, self.path):
            with self.assertRaises(Stop):
                job.apply(proposal, token, path)
        self.assertFalse(self.operations)

    def test_duplicate_bom(self):
        with self.assertRaises(Stop):
            unpack_bom(HEADER + LINE + LINE)

    def test_bad_bom_count(self):
        with self.assertRaises(Stop):
            unpack_bom(HEADER + LINE.replace("\t2\t", "\t1\t"))

    def test_reordered_bom(self):
        self.assertEqual(
            unpack_bom(HEADER + LINE), unpack_bom(HEADER + LINE.replace("R1,R2", "R2,R1"))
        )

    def test_extra_file(self):
        (self.source / "unrelated.txt").write_text("ignored?")
        with self.assertRaises(Stop):
            inventory(self.source)

    def test_two_pages(self):
        (self.page.parent / "P2.esch2").write_bytes(self.page.read_bytes())
        with self.assertRaises(Stop) as caught:
            read_page(self.source)
        self.assertEqual(caught.exception.code, "MULTIPAGE")

    def test_duplicate_identity(self):
        self.page.write_bytes(self.page.read_bytes().replace(b'"R1"', b'"R2"'))
        with self.assertRaises(Stop):
            read_page(self.source)

    def test_hardlink(self):
        (self.source / "copy.epcb2").hardlink_to(self.source / "PCB.epcb2")
        with self.assertRaises(Stop):
            inventory(self.source)

    def test_malformed_readback(self):
        for fault, expected in (
            ("net", "READBACK"),
            ("rule", "NET_DIFF"),
            ("bom", "BOM_SOURCE"),
            ("position", "SOURCE_DIFF"),
            ("persist", "PERSIST"),
            ("noop", "READBACK"),
            ("extra", "EXTRA_FILES"),
            ("stale", "STALE"),
        ):
            with self.subTest(fault=fault):
                self.work = self.path / ("session-" + fault)
                self.fault = fault
                job, proposal, token = self.job()
                with self.assertRaises(Stop) as caught:
                    job.apply(proposal, token, self.out)
                self.assertEqual(caught.exception.code, expected)
                self.assertFalse(self.out.exists())
                if fault != "stale":
                    self.assertEqual(self.baseline, inventory(self.source))
                self.assertFalse(list(self.path.glob(".shield-*")))

    def test_not_authorized(self):
        job, proposal, token = self.job()
        proposal["items"][0]["old"] = "10kΩ"
        with self.assertRaises(Stop):
            job.apply(proposal, token, self.out)
        self.assertFalse(self.operations)
        self.assertFalse(self.out.exists())
