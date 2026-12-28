"""Generate one offline Mandarin evidence report from the public, sanitized trial ledger."""

from __future__ import annotations

import argparse
from pathlib import Path
from urllib.parse import quote

from eda_shield.common import canonical, load

from .paired_replay import ROOT, verify
from .paired_spec import BOARDS, CASES, SOURCES
from .transfer_replay import verify_transfer

DESIGN_NAMES = dict(
    E="EnvMon 环境板", C="CH340 转接板", R="Heyi 接收器", P="Heyi 触控板", I="I²C 基准样板"
)


def payload(root):
    doc = load(root / "observations.json", 12_000_000)
    answers = load(root / "answers.json", 3_000_000)
    doc["names"] = DESIGN_NAMES
    doc["questions"] = {
        k: dict(brief=c.brief, refs=list(c.refs), lock=c.lock, kind=c.group, op=c.op)
        for k, c in CASES.items()
    }
    doc["links"] = {
        k: f"https://github.com/{s['repo']}/tree/{s['revision']}/" + quote(s["prefix"])
        for k, b in BOARDS.items()
        for s in [SOURCES[b]]
    }
    doc["calls"] = {
        k: {x: r[x] for x in ("usage", "total_seconds", "attempts", "prompt_sha256")}
        for k, r in answers.items()
    }
    doc["followup"] = (
        load(root / "followup.json", 4_000_000) if (root / "followup.json").exists() else {}
    )
    doc["transfer"] = load(root / "transfer.json", 2_000_000)["summary"]
    return doc


def create(root, output):
    if not __debug__:
        raise RuntimeError("请在启用断言的情况下生成。")
    verify(root)
    verify_transfer(root / "transfer.json")
    template = Path(__file__).with_name("paired_template.html").read_text("utf8")
    assert template.count("%%LEDGER%%") == 1
    data = (
        canonical(payload(root))
        .decode("utf8")
        .replace("<", r"\u003c")
        .replace(">", r"\u003e")
        .replace("&", r"\u0026")
    )
    html = template.replace("%%LEDGER%%", data)
    with output.open("x", encoding="utf8", newline="\n") as f:
        f.write(html)
    print("已生成", output)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path)
    p.add_argument("--ledger", type=Path, default=ROOT)
    a = p.parse_args()
    create(a.ledger, a.output)
