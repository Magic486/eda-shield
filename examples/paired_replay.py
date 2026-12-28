"""Recompute and check counts. --sources verifies the actual circuits from matching public pins."""

from __future__ import annotations

import argparse
import hashlib
from math import comb
from pathlib import Path

from eda_shield.common import digest, load, parse, require
from eda_shield.native import inspect_project
from eda_shield.project import inventory

from .paired_ablation import VARIANTS, hashes, probe_rows
from .paired_faults import summarize_faults
from .paired_followup import REFINED, detail, paired_fine, recovery_rows, refined_rows, totals
from .paired_metrics import aggregate, fields_by_design
from .paired_score import replay
from .paired_signals import signal_checks
from .paired_spec import ARMS, BOARDS, CASES, SOURCES, plan, sequence
from .paired_symmetry import alias_swaps
from .paired_truth import check_truth

ROOT = Path(__file__).resolve().parents[1] / "docs" / "paired"
FROZEN = "f113c42a4b0d7469752800c60e680e63197312eca34a21df23e4da2e62ec6ba0"
ENGINE = "d3ef8b86f68710cab945ab578a72a826efd58c77"


def boards_from(source_root):
    result = {}
    for name in BOARDS.values():
        src = Path(source_root) / name
        require(inventory(src) == SOURCES[name]["files"], "INPUT", "请使用固定版本的工程文件。")
        print("重新读取", name, flush=True)
        result[name] = inspect_project(src).board
    return result


def check_answers(protocol, runs, expected):
    assert set(runs) <= set(expected)
    for k, v in runs.items():
        assert v["prompt_sha256"] == expected[k]
        assert v["model"] == protocol["model"] and v["effort"] == protocol["effort"]
        assert not v["tools"]
        assert 1 <= len(v["attempts"]) <= 2
        assert all(a["seconds"] >= 0 for a in v["attempts"])
        assert all(a["status"] == "failed" for a in v["attempts"][:-1])
        assert (v["attempts"][-1]["status"] == "ok") == bool(v.get("usage"))
        for attempt in v["attempts"]:
            assert attempt["status"] in {"ok", "failed"}
            assert (attempt["error"] == "") == (attempt["status"] == "ok")
        if v["usage"]:
            u = v["usage"]
            assert all(type(n) is int and n >= 0 for n in u.values())
            assert u["cached_input_tokens"] <= u["input_tokens"]
            assert u["reasoning_output_tokens"] <= u["output_tokens"]
        assert abs(sum(t["seconds"] for t in v["attempts"]) - v["total_seconds"]) < 0.003


def verify_protocol(protocol, runs):
    require(digest(protocol) == FROZEN, "PROTOCOL", "实验清单内容已变化。")
    source = Path(__file__).with_name("paired_spec.py").read_bytes().replace(b"\r\n", b"\n")
    require(
        hashlib.sha256(source).hexdigest() == protocol["spec_sha256"], "SPEC", "题面定义已变化。"
    )
    assert [(c["name"], c["arm"]) for c in protocol["calls"]] == list(sequence())
    expected = {c["name"] + "-" + c["arm"]: c["sha256"] for c in protocol["calls"]}
    check_answers(protocol, runs, expected)
    return expected


def check_original(record, report, extra, answers):
    """Match the released scores to those obtained with the pre-experiment review code."""
    omit = {"native_pass", "retest_pass", "answered", "attempted"}
    cases = [{k: v for k, v in r.items() if k not in omit} for r in report["rows"]]
    outcomes = [r["broad"]["verdicts"] for r in extra["combinations"]]
    assert record == dict(
        engine_commit=ENGINE,
        inputs=len(list(sequence())),
        primary_records=len(answers),
        primary_observations=len(cases),
        primary_score_digest=digest(cases),
        selection_verdicts_digest=digest(outcomes),
        fault_digest=digest(report["faults"]),
    )


def check_receipt(info, row, answer):
    assert info["id"] == row["run"] and row["ready_for_native"]
    assert info["reply_digest"] == digest(answer)
    assert info["input_revision"] == SOURCES[CASES[row["name"]].board]["inventory"]
    assert info["original_unchanged"]
    assert info["plan_id"] == row["plan_id"] and info["changes"] == row["plan"]
    if info["result"] == "PASS":
        assert info["reopened"] and all(
            info["checks"][k] is True
            for k in ("source_equal_to_plan", "netlist_equal_to_plan", "bom_equal_to_plan")
        )
        assert 0 < info["checks"]["bom_components"] <= info["checks"]["components"]
        assert info["checks"]["pins"] > 0
        assert info["input_revision"] != info["copy_revision"]
        assert info["before_hash"] != info["after_hash"]
        assert sum(n.endswith(".esch2") for n in info["changed_files"]) == 1
        assert all(n.endswith((".esch2", ".eprj3")) for n in info["changed_files"])
        if row.get("policy_digest"):
            assert info["policy_digest"] == row["policy_digest"]
    return info["result"] == "PASS"


def attach(rows, records, receipts, retries):
    for r in rows:
        key = r["run"]
        record = records.get(key)
        r["answered"] = bool(record and record.get("usage") and record["answer"])
        r["attempted"] = bool(record)
        if r.get("reused"):
            continue
        for flag, source in (("native_pass", receipts), ("retest_pass", retries)):
            if key in source:
                r[flag] = check_receipt(source[key], r, record["answer"])
    return rows


def complete_slots(records):
    return {
        n + "-" + a: records.get(n + "-" + a, dict(answer="", usage=None)) for n, a in sequence()
    }


def check_rows(rows, answers, native, replications, strict):
    ready = {r["run"] for r in rows if r["ready_for_native"] and not r["reused"]}
    assert set(native) <= ready
    assert set(replications) <= {k for k, v in native.items() if v["result"] != "PASS"}
    if strict:
        assert set(native) == ready
    for r in rows:
        key = r["run"]
        answer = answers.get(key)
        assert r["attempted"] == (key in answers)
        assert r["answered"] == bool(answer and answer.get("usage") and answer["answer"])
        assert r["exact"] == bool(r["expected"] and r["selected"] == r["expected"])
        if r["action"] != "invalid":
            assert r["answered"]
            raw = parse(answer["answer"])
            assert all(raw[x] == r[x] for x in ("action", "ids", "reason"))
            if r["arm"] != "shield" and r["action"] == "select":
                assert sorted(r["ids"]) == r["selected"]
        if r["eligible"]:
            assert r["model_ok"] == r["exact"]
            assert not r["workflow_ok"] or r["model_ok"]
        if not r["answered"]:
            assert not r["model_ok"] and not r["workflow_ok"]
        if r["ready_for_native"]:
            assert r["write"] and r["workflow_ok"] and r["code"] == "REVIEW"
            assert sorted(ch["ref"] for ch in r["plan"]) == r["expected"]
            assert digest(sorted(r["plan"], key=lambda a: a["ref"])) == r["plan_id"]
        for flag, receipts in (("native_pass", native), ("retest_pass", replications)):
            assert (flag in r) == (key in receipts and not r["reused"])
            if flag in r:
                assert r[flag] == check_receipt(receipts[key], r, answer["answer"])


def compare_controls(group, controls):
    """Equal plans should have equal normalized snapshots, independent of the editor run."""
    for source in ("native", "replication"):
        for key, entry in group[source].items():
            baseline = controls[key[:2] + "-shield"]
            assert entry["plan_id"] == baseline["plan_id"]
            assert entry["input_revision"] == baseline["input_revision"]
            if entry["result"] == "PASS" and baseline["result"] == "PASS":
                for attr in ("before_hash", "after_hash", "checks"):
                    assert entry[attr] == baseline[attr], (key, source, attr)


def check_followup(doc, primary, rec, protocol, boards, strict):
    cases = doc["combinations"]
    assert {c["case"] for c in cases} == {k for k, c in CASES.items() if c.group in "WF"}
    assert len(cases) == 10
    assert totals(cases) == doc["totals"]
    for c in cases:
        for name, metric in c.items():
            if name == "case":
                continue
            assert sum(metric["legal"].values()) == 1
            assert sum(metric["wrong"].values()) == comb(metric["candidates"], metric["count"]) - 1
            for category in ("one_off", "same_value"):
                assert all(v <= metric["wrong"][k] for k, v in metric[category].items())
    p = doc["path_control"]
    assert len(p["rejects"]) == 2 and all(
        r["code"] == "CHAIN_MISMATCH" and not r["delivered"] for r in p["rejects"]
    )
    assert p["receipt"]["result"] == "PASS" and p["receipt"]["original_unchanged"]
    assert p["receipt"]["after_hash"] == primary["controls"]["PW-shield"]["after_hash"]
    missing = {k for k, v in rec.items() if not v["usage"] and not v["answer"]}
    extra, fine = doc["secondary"], doc["refined"]
    probes = doc["ablation"]
    fixed = load(Path(__file__).with_name("paired_ablation_hashes.json"))
    assert list(fixed) == list(VARIANTS)
    assert [r["run"] for r in probes["rows"]] == list(fixed)
    check_answers(protocol, probes["answers"], fixed)
    assert set(extra["answers"]) <= missing
    verify_protocol(protocol, extra["answers"])
    check_answers(protocol, fine["answers"], REFINED)
    if strict:
        assert set(extra["answers"]) == missing and set(fine["answers"]) == set(REFINED)
        assert set(probes["answers"]) == set(fixed)
    assert [r["run"] for r in fine["rows"]] == list(REFINED)
    assert [r["run"] for r in extra["rows"]] == [
        r["run"] for r in primary["rows"] if r["run"] in extra["answers"]
    ]
    for group in (extra, fine, probes):
        compare_controls(group, primary["controls"])
        check_rows(group["rows"], group["answers"], group["native"], group["replication"], strict)
    filled = list(recovery_rows(primary["rows"], extra["rows"]))
    assert doc["if_service_restored"] == aggregate(filled, {**rec, **extra["answers"]})
    assert doc["fine_pairs"] == paired_fine(primary["rows"], fine["rows"])
    if boards:
        assert detail(boards) == {k: doc[k] for k in ("combinations", "totals", "uniqueness")}
        assert hashes(boards) == fixed
        raw = list(probe_rows(boards, probes["answers"]))
        assert probes["rows"] == attach(
            raw, probes["answers"], probes["native"], probes["replication"]
        )
        new = [
            r
            for r in replay(boards, complete_slots(extra["answers"]))
            if r["run"] in extra["answers"]
        ]
        assert extra["rows"] == attach(new, extra["answers"], extra["native"], extra["replication"])
        fres = list(refined_rows(boards, fine["answers"]))
        assert fine["rows"] == attach(fres, fine["answers"], fine["native"], fine["replication"])


def verify(root=ROOT, boards=None, strict=True):
    read = lambda name: load(Path(root) / (name + ".json"), 12_000_000)
    protocol = read("protocol")
    rec = read("answers")
    report = read("observations")
    ids = verify_protocol(protocol, rec)
    if strict:
        assert set(rec) == set(ids)
        assert len(report["controls"]) == 10
    cases = report["rows"]
    assert [(r["name"], r["arm"]) for r in cases] == [(n, a) for n in CASES for a in ARMS]
    assert report["metrics"] == aggregate(cases, rec)
    assert len(report["faults"]) == 80 and len(report["role_tests"]) == 40
    assert len(report["swaps"]) == 5 and len(report["designs"]) == 5
    check_rows(cases, rec, report["native"], report["replication"], strict)
    manifest = {(r["name"], r["arm"]): r["fields"] for r in protocol["calls"]}
    for r in cases:
        c = CASES[r["name"]]
        run = (c.key if r["arm"] == "shield" else c.name) + "-" + r["arm"]
        assert r["run"] == run
        assert r["reused"] == (c.name != run.split("-")[0])
        assert sorted(c.refs) == r["expected"]
        assert r["exposure"] == manifest[(run.split("-")[0], r["arm"])]
        assert r["eligible"] == (c.group in "LWF") and r["write"] == (c.group in "WF")
    for name, info in report["controls"].items():
        c = CASES[name[:2]]
        assert c.group in "WF" and info["original_unchanged"]
        assert sorted(i["ref"] for i in info["changes"]) == sorted(c.refs)
        if info["result"] == "PASS":
            assert info["reopened"] and all(info["checks"].values())
    compare_controls(report, report["controls"])
    assert report["physical"]["output_created"] is False
    assert report["physical"]["B"] == "PROTECTED" and report["physical"]["stale"] == "STALE"
    assert report["physical"]["answer_digest"] == digest(rec["EW-shield"]["answer"])
    assert report["physical"]["changed_pin_rows"] == 1
    assert report["physical"]["preview_identical"] and report["physical"]["originals_unchanged"]
    followup = read("followup")
    check_followup(followup, report, rec, protocol, boards, strict)
    if strict:
        check_original(read("original-engine"), report, followup, rec)
    if boards:
        check_truth(boards)
        assert plan(boards) == protocol["calls"]
        assert fields_by_design(boards) == report["designs"]
        new = attach(
            list(replay(boards, complete_slots(rec))), rec, report["native"], report["replication"]
        )
        assert new == cases
        assert summarize_faults(boards) == report["faults"]
        assert signal_checks(boards) == report["role_tests"]
        assert list(alias_swaps(boards)) == report["swaps"]
    print(
        f"{len(rec)}/{len(ids)} 个计划推理槽已有记录，其中 {sum(bool(v['answer']) for v in rec.values())} 个有正文。"
    )
    for a in ARMS:
        s = report["metrics"]["scores"][a]
        e = s["eligible"]
        p = s["protected"]
        print(
            a,
            "可做题",
            e["right_workflow"],
            "/",
            e["observed"],
            "收到答复。保护题",
            p["right_workflow"],
            "/",
            p["observed"],
            "收到答复。",
        )
    f = [v for v in report["faults"] if v["scope"] == "broad" and not v["valid"]]
    print("注入故障提前拒绝", sum(not v["admit"] for v in f), "/", len(f))
    counts = followup["totals"]["broad"]
    print("等数量选错对象，提前拒绝", counts["blocked"], "/", counts["attempts"])
    print(
        "精细用途复测",
        followup["fine_pairs"]["refined"]["right_workflow"],
        "/",
        followup["fine_pairs"]["refined"]["observed"],
    )
    print("重算通过。" if not boards else "原理图快照、提示哈希、逐题判分和故障注入复核通过。")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--sources",
        type=Path,
        help="可选。含五个工程子目录的本地根目录。需要专业版，只读临时副本。",
    )
    parser.add_argument("--ledger", type=Path, default=ROOT)
    opts = parser.parse_args()
    if not __debug__:
        raise SystemExit("复核需要启用 Python 断言。")
    verify(opts.ledger, boards_from(opts.sources) if opts.sources else None)
