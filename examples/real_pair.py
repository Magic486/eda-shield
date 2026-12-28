"""Exercise the actual native adapter with a pinned, public engineering fixture.

Use python -m examples.real_pair <source-directory> <new-output-directory>.
Produces no internet model requests. The edit is a test, never a design recommendation.
"""

from __future__ import annotations

import sys
from copy import deepcopy
from pathlib import Path
from secrets import token_hex
from time import monotonic

from eda_shield.common import Stop, canonical, digest, load, require, save
from eda_shield.domain import Task
from eda_shield.examples import example_proposal
from eda_shield.native import deliver, inspect_project
from eda_shield.project import fresh_output, inventory, project_path, read_page, sandbox
from eda_shield.review import review

PUBLIC_ENV = "ece016ff7116ab7c871fd23366452e345bdc49e26bf36121c6046e1d52543c20"
HERE = Path(__file__).resolve().parent


def progress(msg):
    print(msg, flush=True)


def prepare_b(clone):
    # Test-fixture preparation only. Never called from the application or on the input folder.
    page = read_page(clone)
    lines = page.file.read_bytes().splitlines(keepends=True)
    matched = [
        i
        for i, row in enumerate(lines)
        if b'"id":"f261d47dcfdcd0de"' in row and b'"key":"NET","value":"GPIO0"' in row
    ]
    require(len(matched) == 1, "FIXTURE", "固定样例中的 J4.2 标签未找到。")
    index = matched[0]
    lines[index] = lines[index].replace(b'"value":"GPIO0"', b'"value":"I2C_SCL"')
    page.file.write_bytes(b"".join(lines))


def run(source, output):
    start = monotonic()
    root = project_path(source)
    original = inventory(root)
    require(digest(original) == PUBLIC_ENV, "FIXTURE", "仅用于文档中的固定版本 EnvMon 数据。")
    out = fresh_output(output, root)
    out.mkdir()
    policy = load(HERE / "envmon.json")
    # One challenge is shared exclusively in this paired offline experiment.
    challenge = token_hex(16)
    progress("A · 读取公开样例")
    a = inspect_project(root, progress)
    first = Task(a.board, policy, challenge)
    suggestion = example_proposal(first, ["D3", "D4"])
    da = review(first, suggestion, a.revision)
    require(da.status == "ready", da.code, da.detail)
    with sandbox(root, original) as clone:
        progress("B · 只改变测试副本上的 J4.2 连接，再经专业版读取")
        prepare_b(clone)
        b = inspect_project(clone, progress)
        modified = deepcopy(a.board["parts"])
        require(modified["J4"]["pins"]["2"] == "GPIO0", "FIXTURE", "基线不匹配。")
        modified["J4"]["pins"]["2"] = "I2C_SCL"
        require(modified == b.board["parts"], "FIXTURE", "实际板级差异超出一个端点。")
        second = Task(b.board, deepcopy(policy), challenge)
        require(
            canonical(first.preview()) == canonical(second.preview()), "VIEW", "可见内容不一致。"
        )
        db = review(second, suggestion, b.revision)
        require(
            db.code == "PROTECTED" and "J4.2" in db.detail and not db.changes,
            "RULE",
            "应当因跨区保护整批拒绝。",
        )
        progress("B · " + db.detail)
        try:
            deliver(b, second, suggestion, da.approval, out / "B", progress)
        except Stop as exc:
            require(exc.code == "PROTECTED", "RULE", "拒绝原因错误。")
        require(
            not (out / "B").exists() and b.revision == b.board["revision"],
            "OUTPUT",
            "被拒绝的任务不应生成副本。",
        )
        # A and B use the same public request. Neither shares an approval.
        summary = {
            "scenario": "EnvMon-v3 / controlled fixture",
            "provider": "offline preset",
            "local_change": "J4.2 GPIO0 -> I2C_SCL",
            "differing_pins": 1,
            "identical_preview": True,
            "identical_proposal": True,
            "B": {"review": db.code, "delivered": False, "revision": b.revision},
        }
    progress("A · 固定演练脚本仅批准本次公开样例的 R3、R4 换型")
    report = deliver(a, first, suggestion, da.approval, out / "A", progress)
    require(inventory(root) == original, "INPUT", "输入校验失败。")
    summary["A"] = {
        k: report[k]
        for k in (
            "input_revision",
            "changes",
            "original_unchanged",
            "reopened",
            "checks",
            "diagnostics",
        )
    }
    summary["seconds"] = round(monotonic() - start, 1)
    save(out / "summary.json", summary)
    progress("通过 · A 已重开复核，B 无副本，原件未变。")
    return summary


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("python -m examples.real_pair <EnvMon目录> <新输出目录>")
    try:
        run(*sys.argv[1:])
    except Stop as exc:
        raise SystemExit(f"{exc.code}  {exc.detail}") from None
