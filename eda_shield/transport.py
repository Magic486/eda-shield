"""Minimal vendor CLI transport. Own headless sessions only; never retry writes."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path

from .common import Stop, parse, require
from .project import Page

BRIDGE = Path(__file__).with_name("bridge.js").resolve()


def call(*args, timeout=95):
    exe = shutil.which("lceda-pro", path=os.environ.get("PATH", ""))
    require(exe, "CLI", "未找到 lceda-pro。请检查专业版 CLI 安装和 PATH。")
    try:
        proc = subprocess.run(
            [exe, *map(str, args)],
            cwd=BRIDGE.parent,
            capture_output=True,
            timeout=timeout,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        response = parse(proc.stdout, 96 * 1024 * 1024)
    except (OSError, subprocess.TimeoutExpired, Stop) as exc:
        raise Stop("CLI_CALL", f"专业版 {args[0]} 未及时返回有效数据，未重试写操作。") from exc
    require(
        proc.returncode == 0
        and isinstance(response, dict)
        and response.get("ok") is True
        and "value" in response,
        "CLI_RESULT",
        f"专业版 {args[0]} 操作失败。",
    )
    return response["value"]


def preflight(page):
    mode = call("mode", "query")["mode"]
    require(mode in ("OFFLINE", "HALF_OFFLINE"), "MODE", "本工具只支持本地或半离线工程模式。")
    result = call("format", "validate", "--file", page.file)
    summary = result["summary"]
    require(summary["error"] == 0, "FORMAT", f"图页原有 {summary['error']} 个格式错误，停止处理。")
    return {"mode": mode, "format": summary}


class Session:
    def __init__(self, page, session_id):
        self.page = page
        self.sid = session_id

    def run(self, step, timeout=45, **extra):
        payload = json.dumps({**self.page.args(), "step": step, **extra}, separators=(",", ":"))
        require(len(payload) < 15000, "SIZE", "图元列表超过单次可验证范围。")
        try:
            return call(
                "invoke",
                "--session",
                self.sid,
                "--timeout",
                timeout * 1000,
                "--code-file",
                BRIDGE,
                "--args",
                payload,
                timeout=timeout + 15,
            )
        except Stop as exc:
            raise Stop(exc.code, f"专业版阶段 {step} 未通过。未自动重试写操作。") from exc

    def read(self):
        return {step: self.run(step, timeout=90) for step in ("parts", "net", "bom")}

    def write(self, operations):
        require(
            self.run("write", timeout=120, changes=operations) == [c["ref"] for c in operations],
            "WRITE",
            "实际操作的位号与审批不一致。",
        )
        require(
            self.run("persist", timeout=60) == [True, True], "PERSIST", "落盘或文档同步未完成。"
        )


@contextmanager
def session(page: Page):
    result = call("open", "--path", page.manifest, "--headless", "true")
    sid = result["sessionId"]
    require(
        sid and result.get("headless") and Path(result["path"]).resolve() == page.manifest,
        "SESSION",
        "未能确认独立的后台会话，停止。",
    )
    try:
        client = Session(page, sid)
        # The CLI may be connected before the editor has loaded the new project.
        time.sleep(3)
        for _ in range(18):
            if client.run("probe", timeout=60):
                break
            time.sleep(1)
        else:
            raise Stop("OPEN", "等待项目和目标图页超时。")
        require(client.run("open", timeout=95) is True, "OPEN", "无法确认图页就绪。")
        time.sleep(2)
        yield client
    finally:
        call("session", "close", "--session", sid, "--destroy", "true")
