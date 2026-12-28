"""Private local task folders for human review. Never give the agent this directory."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from secrets import token_hex

from .common import Stop, load, require, save
from .domain import Task
from .native import Scan, deliver, inspect_project, quiet
from .project import fresh_output, plain, project_path, read_page
from .review import authorized, review, supplement

RECORD = "session.private.json"
VIEW = "preview.json"
CLOSED = "closed.private.json"


def write_workspace(path, scan, task):
    folder = fresh_output(path, scan.root)
    folder.mkdir(mode=0o700)
    record = {
        "schema": 1,
        "root": str(scan.root),
        "snapshot": scan.snapshot,
        "board": task.board,
        "policy": task.policy,
        "ticket": task.ticket,
        "diagnostics": scan.diagnostics,
        "binding": task.binding,
    }
    save(folder / RECORD, record)
    save(folder / VIEW, task.preview())
    return folder


def prepare(source, policy, workspace, progress=quiet):
    root = project_path(source)
    output = fresh_output(workspace, root)
    scan = inspect_project(root, progress)
    task = Task(scan.board, policy, token_hex(16))
    return write_workspace(output, scan, task)


@dataclass
class Job:
    folder: Path
    scan: Scan
    task: Task

    @classmethod
    def open(cls, folder):
        from .audit import board_from

        path = Path(folder).resolve(strict=True)
        require(not os.path.lexists(path / CLOSED), "CLOSED", "这次任务已结束，请重新准备。")
        plain(path / RECORD)
        record = load(path / RECORD, 120_000_000)
        require(record["schema"] == 1, "VERSION", "本地任务版本不支持。")
        root = project_path(record["root"])
        scan = Scan(root, record["board"], record["snapshot"], record["diagnostics"])
        task = Task(scan.board, record["policy"], record["ticket"])
        require(
            task.binding == record["binding"] and task.preview() == load(path / VIEW),
            "CHANGED",
            "预览或本机记录被修改，请重新准备任务。",
        )
        require(scan.revision == task.board["revision"], "STALE", "工程已变化，请重新读取与审批。")
        require(
            board_from(scan.snapshot, read_page(root), scan.revision) == scan.board,
            "CHANGED",
            "本地快照无法复核。",
        )
        return cls(path, scan, task)

    def review(self, proposal):
        return review(self.task, proposal, self.scan.revision)

    def close(self, reason):
        try:
            save(self.folder / CLOSED, {"status": reason})
        except FileExistsError as exc:
            raise Stop("CLOSED", "该任务已经使用或取消。") from exc

    def extend(self, proposal, field, output):
        task = supplement(self.task, proposal, field, self.scan.revision)
        folder = fresh_output(output, self.folder, self.scan.root)
        self.close("superseded")
        return write_workspace(folder, self.scan, task)

    def apply(self, proposal, approval, out, progress=quiet):
        authorized(self.task, proposal, approval, self.scan.revision)
        target = fresh_output(out, self.folder, self.scan.root)
        # Exclusive local claim before any write. Even failures require a fresh approval.
        self.close("execution_started")
        return deliver(self.scan, self.task, proposal, approval, target, progress)
