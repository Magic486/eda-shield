"""Schematic-only transaction with a fresh read at apply time and an independent reopen."""

from __future__ import annotations

import os
import shutil
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path

from .audit import board_from, compare, compile_operations, normalize
from .common import digest, require, save
from .project import fresh_output, inventory, project_path, read_page, sandbox
from .review import authorized
from .transport import preflight, session


def quiet(_):
    pass


@dataclass(frozen=True)
class Scan:
    root: Path
    board: dict
    snapshot: dict
    diagnostics: dict

    @property
    def revision(self):
        return digest(inventory(self.root))


def inspect_project(source, progress=quiet):
    root = project_path(source)
    progress("核对输入文件并创建一次性副本")
    original = inventory(root)
    with sandbox(root, original) as copy:
        page = read_page(copy)
        diagnostics = preflight(page)
        progress("读取嘉立创源对象、网表和物料表")
        with session(page) as cli:
            current = normalize(cli.read())
        board = board_from(current, page, digest(original))
    return Scan(root, board, current, diagnostics)


def _run(scan, task, proposal, approval, changes, copy, original, progress):
    page = read_page(copy)
    diagnostics = preflight(page)
    require(diagnostics == scan.diagnostics, "ENV", "运行模式或格式诊断已变化。")
    progress("重新读取工程副本并核对审批版本")
    with session(page) as cli:
        current = normalize(cli.read())
        current_board = board_from(current, page, digest(original))
        require(
            current == scan.snapshot and current_board == task.board,
            "STALE",
            "源对象、连接或物料表已变化，请重新预览。",
        )
        operations = compile_operations(current, page, changes)
        require(
            changes == authorized(task, proposal, approval, scan.revision),
            "APPROVAL",
            "审批的操作已经变化。",
        )
        progress("只在一次性副本写入，等待保存与同步")
        cli.write(operations)
    progress("已关闭写入会话，重新打开磁盘副本")
    after_page = read_page(copy)
    with session(after_page) as cli:
        actual = normalize(cli.read())
    progress("比对全部源对象、引脚网络和物料表")
    reopened = board_from(actual, after_page, digest(original))
    checks = compare(task, current, changes, actual, reopened)
    after = preflight(after_page)
    require(diagnostics == after, "FORMAT_DIFF", "重开后模式或格式诊断变化。")
    files = inventory(copy)
    changed = sorted(k for k in original if files.get(k) != original[k])
    schematic = page.file.relative_to(copy).as_posix()
    require(
        original.keys() == files.keys()
        and page.file == after_page.file
        and schematic in changed
        and set(changed) <= {page.manifest.name, schematic},
        "EXTRA_FILES",
        "检测到非预期的文件变化或图页未落盘。",
    )
    require(scan.revision == digest(original), "STALE", "原工程已在执行期间变更。")
    return {
        "status": "verified_schematic_copy",
        "input_revision": digest(original),
        "copy_revision": digest(files),
        "review": approval,
        "changes": [asdict(c) for c in changes],
        "changed_files": changed,
        "reopened": True,
        "original_unchanged": True,
        "checks": checks,
        "diagnostics": diagnostics,
        "before_hash": digest(current),
        "after_hash": digest(actual),
        "scope": "仅核对原理图。未同步 PCB，未验证电气适用性，禁止直接投产。",
    }


def deliver(scan, task, proposal, approval, out, progress=quiet):
    """Expose an entire package only after all checks and input re-verification have passed."""
    original = inventory(scan.root)
    require(scan.board == task.board, "STALE", "本机记录与工程不一致。")
    changes = authorized(task, proposal, approval, digest(original))
    target = fresh_output(out, scan.root)
    with tempfile.TemporaryDirectory(prefix=".shield-release-", dir=target.parent) as td:
        stage = Path(td) / "result"
        stage.mkdir()
        with sandbox(scan.root, original, parent=td) as copy:
            report = _run(scan, task, proposal, approval, changes, copy, original, progress)
            # Windows may keep a handle to the opened EDA directory after session close.
            # Copy only the verified set and check the bytes again before publication.
            for name in original:
                destination = stage / "project" / name
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(copy / name, destination)
        save(stage / "report.private.json", report)
        require(not os.path.lexists(target), "EXISTS", "目标在运行期间已创建。")
        require(
            digest(inventory(stage / "project")) == report["copy_revision"],
            "CHANGED",
            "输出副本在核验后发生变化。",
        )
        require(inventory(scan.root) == original, "STALE", "原件已变动，停止交付。")
        stage.rename(target)
    return report
