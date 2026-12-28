"""Audit the independent 17-input screening result. No edits, no model.

Default is offline. --fetch requires an empty destination name and downloads only
the fixed design files consulted by the screen. --sources rechecks the files
through JLCEDA Pro. Layout/size exclusions were decided from upstream trees.
"""

from __future__ import annotations

import argparse
import re
import tempfile
from collections import Counter
from pathlib import Path, PurePosixPath

from eda_shield.audit import board_from, normalize
from eda_shield.common import Stop, digest, load, require
from eda_shield.project import TYPES, fresh_output, inventory, read_page, sandbox
from eda_shield.transport import preflight, session

from .fetch import retrieve

SOURCES = Path(__file__).with_name("transfer_sources.json")
OUTCOMES = SOURCES.parents[1] / "docs" / "paired" / "transfer.json"
SAMPLE = "36ab7ae7af9f7b3730e6a3e3edac1d16d076f94475966217573b56930825c43d"
SIGNAL = re.compile(r"(?:(?:USB|TYPEC|USB_C|TYPE_C)_?)?CC_?([12])", re.I)


def selection(components):
    """Exact task eligibility only. A net name alone confers no write permission."""
    by_channel = {"1": [], "2": []}
    for ref, part in components.items():
        if part["kind"] != "resistor" or part["value"] != "5.1kΩ":
            continue
        nets = [v.upper() for v in part["pins"].values()]
        if "GND" not in nets:
            continue
        for net in nets:
            match = SIGNAL.fullmatch(net)
            if match:
                by_channel[match[1]].append(ref)
    if any(len(v) != 1 for v in by_channel.values()):
        return []
    return [by_channel[n][0] for n in ("1", "2")]


def unbound_summary(snapshot):
    missing = Counter()
    resistors = 0
    for row in snapshot["net"]["components"].values():
        props = row["props"]
        ref = props["Designator"]
        if not re.fullmatch(r"R[1-9][0-9]*", ref):
            continue
        resistors += 1
        fields = snapshot["parts"][ref]["properties"]
        for name in ("Supplier Part", "Manufacturer Part"):
            if not props.get(name) and not fields.get(name):
                missing[name] += 1
    return dict(parts=len(snapshot["parts"]), resistors=resistors, missing=dict(missing))


def check(row, root):
    # The CLI runs in an isolated working directory.
    root = root.absolute()
    original = inventory(root)
    require(row["files"] == original, "INPUT", "本地文件和筛选时的版本不同。")
    actual = "READ"
    details = None
    try:
        page = read_page(root)
        nr = sum(bool(re.fullmatch("R[0-9]+", ref)) for ref in page.refs)
        require(2 <= nr <= 64, "R_COUNT", "样例电阻数不在预定范围。")
        preflight(page)
        with sandbox(root, original) as tmp:
            copied = read_page(tmp)
            with session(copied) as cli:
                snapshot = normalize(cli.read())
            details = unbound_summary(snapshot)
            board = board_from(snapshot, copied, digest(original))
            if selection(board["parts"]):
                actual = "HAS_CC"
    except Stop as err:
        actual = err.code
    assert original == inventory(root)
    assert actual == row["status"], (row["index"], row["status"], actual)
    if row.get("diagnostic"):
        assert details == row["diagnostic"]


def acquire(rows, seeds, dest):
    out = fresh_output(dest)
    with tempfile.TemporaryDirectory(prefix=".transfer-", dir=out.parent) as tmp:
        samples = Path(tmp) / "inputs"
        samples.mkdir()
        for row, seed in zip(rows, seeds, strict=True):
            files = row.get("files")
            if not files:
                continue
            folder = samples / str(row["index"])
            info = dict(
                repo=seed["repo"],
                revision=seed["rev"],
                prefix=seed["path"][: -len(PurePosixPath(seed["path"]).name)],
            )
            for name, ref in files.items():
                p = PurePosixPath(name)
                require(
                    not p.is_absolute()
                    and not set(p.parts) & {"..", ".git"}
                    and "\\" not in name
                    and ":" not in name
                    and p.suffix in TYPES,
                    "PATH",
                    "样例文件名异常。",
                )
                file = folder.joinpath(*p.parts)
                require(file.resolve().is_relative_to(folder.resolve()), "PATH", "路径越界。")
                file.parent.mkdir(parents=True, exist_ok=True)
                with file.open("xb") as f:
                    f.write(retrieve(info, name, ref))
            assert inventory(folder) == files
            print("已校验", row["index"], flush=True)
        fresh_output(out)
        samples.rename(out)


def verify_transfer(outcomes=OUTCOMES, fetch=None, sources=None):
    if not __debug__:
        raise RuntimeError("筛选复核需要启用 Python 断言。")
    seeds = load(SOURCES)
    doc = load(outcomes, 2_000_000)
    rows = doc["records"]
    assert digest(seeds) == doc["candidate_digest"] == SAMPLE
    assert len(seeds) == len({s["repo"] for s in seeds}) == 17
    assert [r["index"] for r in rows] == [k["index"] for k in seeds]
    assert Counter(r["status"] for r in rows) == doc["summary"]
    for r in rows:
        if r["status"] == "FILE_LAYOUT":
            assert r["pages"] != 1 or r["projects"] != 1
        elif r["status"] == "SIZE":
            assert r["bytes"] > 12_000_000
        else:
            assert r["pages"] == r["projects"] == 1
            assert r["files"] and digest(r["files"]) == r["manifest"]
            if r["status"] == "SOURCE_FIELDS":
                d = r["diagnostic"]
                assert (
                    d["resistors"]
                    == d["missing"]["Supplier Part"]
                    == d["missing"]["Manufacturer Part"]
                )
    if fetch:
        acquire(rows, seeds, fetch)
    if sources:
        for r in rows:
            if r.get("files"):
                print("只读复核", r["index"], flush=True)
                check(r, sources / str(r["index"]))
    print("已核对独立候选", len(rows), "份。符合预定题目", doc["summary"].get("HAS_CC", 0), "份。")
    print(doc["summary"])
    return doc


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    g = p.add_mutually_exclusive_group()
    g.add_argument("--fetch", type=Path, help="下载固定的公开测试输入到全新目录。")
    g.add_argument("--sources", type=Path, help="在已有的本地公开样例上复核。")
    args = p.parse_args()
    verify_transfer(fetch=args.fetch, sources=args.sources)
