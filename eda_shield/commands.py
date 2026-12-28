"""Human-operated CLI for the real project and offline proposal exchange."""

from __future__ import annotations

import sys

from .common import load, pretty, require
from .native import inspect_project
from .workspace import Job, prepare


def progress(text):
    print("· " + text, file=sys.stderr, flush=True)


def add_commands(commands):
    body = commands.add_parser("request", help="本机预览 OpenAI 的完整请求正文，不发送")
    body.add_argument("workspace")
    send = commands.add_parser("send", help="向 OpenAI 官方接口发送一次本人核对过的正文，可能计费")
    send.add_argument("workspace")
    send.add_argument("--approve-send", required=True, help="本次完整请求的 SHA-256")
    send.add_argument("--out", required=True, help="新的提案 JSON 文件")
    scan = commands.add_parser("inspect", help="只读临时副本，在本机列出器件与网络")
    scan.add_argument("source")
    create = commands.add_parser("prepare", help="读取单页工程，创建本地工作区和分享预览")
    create.add_argument("source")
    create.add_argument("policy", help="工程师确认的本地授权 JSON")
    create.add_argument("workspace", help="全新本地目录，不可与工程重叠")
    for action, help_text in (
        ("preview", "核对本次允许分享的数据"),
        ("review", "离线审查一份提案，输出供本人核对的计划及确认码"),
        ("extend", "按本人授权补充一个字段，原请求作废"),
        ("cancel", "结束本次任务，不再接受后续修改"),
        ("apply", "重新核对已批准的提案并只向新目录交付复核通过的副本"),
    ):
        sub = commands.add_parser(action, help=help_text)
        sub.add_argument("workspace")
        if action not in ("preview", "cancel"):
            sub.add_argument("proposal", help="不可信的提案 JSON 文件")
        if action in ("extend", "apply"):
            sub.add_argument("--out", required=True, help="全新目录，父级须存在")
        if action == "extend":
            sub.add_argument("--allow", required=True, choices=("value", "links", "roles"))
        if action == "apply":
            sub.add_argument("--approve", required=True, help="逐项复核 review 后取得的本机确认码")


def run(args):
    if args.command == "inspect":
        scan = inspect_project(args.source, progress)
        print(
            pretty(
                {
                    "scope": "仅本机查看。包含真实器件和网络，不要分享。",
                    "board": scan.board,
                    "diagnostics": scan.diagnostics,
                }
            ),
            end="",
        )
        return 0
    if args.command == "prepare":
        prepare(args.source, load(args.policy), args.workspace, progress)
        progress("已生成本机工作区。请核对下方预览，仅分享本人确认过的 preview.json。")
    job = Job.open(args.workspace)
    if args.command in ("request", "send"):
        from .model import ENDPOINT, HOST, exchange, request_bytes, request_hash

        if args.command == "request":
            body = request_bytes(job.task)
            progress(f"仅预览 · POST https://{HOST}{ENDPOINT} · {len(body)} 字节")
            progress(f"正文 SHA-256 {request_hash(body)}")
            progress("发送可能计费。请核对整个正文，不要将本地工作区交给模型。")
            sys.stdout.buffer.write(body)
            return 0
        decision = exchange(job, args.approve_send, args.out)
        progress("已收到提案。尚未写入工程，请在本机独立运行 review。")
        print(decision.code)
        return {"ask": 3, "denied": 2}.get(decision.status, 0)
    if args.command in ("prepare", "preview"):
        print(pretty(job.task.preview()), end="")
        return 0
    if args.command == "cancel":
        job.close("cancelled")
        progress("本次任务已取消，未交付任何副本。")
        return 0
    proposal = load(args.proposal)
    if args.command == "review":
        decision = job.review(proposal)
        progress("仅限本机查看。确认对象、值和选料后再使用确认码。")
        local = decision.local()
        if decision.status == "ask":
            fields = job.task.policy["fields"]
            local["after_consent"] = fields + [decision.ask]
        print(pretty(local), end="")
        return {"denied": 2, "ask": 3}.get(decision.status, 0)
    if args.command == "extend":
        folder = job.extend(proposal, args.allow, args.out)
        progress("旧请求已停用。请重新核对下面的累计预览。")
        print(pretty(Job.open(folder).task.preview()), end="")
        return 0
    require(args.command == "apply", "COMMAND", "无法识别的操作。")
    report = job.apply(proposal, args.approve, args.out, progress)
    print(pretty(report), end="")
    return 0
