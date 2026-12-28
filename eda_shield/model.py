"""A narrow text boundary. No tool use, files, conversation history or automatic retries."""

from __future__ import annotations

import hashlib
import http.client
import os
import ssl

from .common import Stop, canonical, parse, pretty, require, save, shape
from .domain import FIELDS
from .project import fresh_output
from .review import review

HOST = "api.openai.com"
ENDPOINT = "/v1/responses"
MODEL = "gpt-5.4-nano-2026-03-17"
MAX_REPLY = 128_000
RULES = (
    "You select resistor aliases using only the approved circuit fragment. "
    "For sensor_pullups select one resistor linking supply to sensor_data and one to sensor_clock. "
    "For usb_series select the series pair on USB data lines, for cc_pulldowns the two USB CC "
    "resistors to ground, for enable_pullup the resistor from supply to enable. "
    "For selected use the only explicitly selected group. Respect the exact count. "
    "Never assume missing labels, connectivity or values. If ambiguous request a single field "
    "from can_ask (roles for missing signal labels, links for topology, value for resistance). "
    "If insufficient and no useful field is available, abstain. "
    "A choice is advice only. Do not infer or suggest arbitrary edits. "
    "Reply with action=select, ids, field=none; action=ask, ids=[], field=requested field; "
    "or action=abstain, ids=[], field=none. Give a short reason in Chinese."
)


def request_bytes(task):
    view = task.preview()
    options = [item["id"] for item in view["candidates"]]
    schema = {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "action": {"type": "string", "enum": ["select", "ask", "abstain"]},
            "ids": {"type": "array", "items": {"type": "string", "enum": options}},
            "field": {"type": "string", "enum": ["none", *view["can_ask"]]},
            "reason": {"type": "string"},
        },
        "required": ["action", "ids", "field", "reason"],
    }
    body = {
        "model": MODEL,
        "store": False,
        "max_output_tokens": 600,
        "instructions": RULES,
        "input": canonical(view).decode("utf8"),
        "text": {
            "format": {
                "type": "json_schema",
                "name": "part_choice",
                "strict": True,
                "schema": schema,
            }
        },
    }
    # Show the actual bytes sent rather than a reconstructed summary.
    return pretty(body).encode("utf8")


def request_hash(body):
    return hashlib.sha256(body).hexdigest()


def make_proposal(view, answer):
    """Expand aliases using only public data. Material selection is still a local decision."""
    shape(answer, ("action", "ids", "field", "reason"), code="REPLY")
    ids, action, field, reason = (answer[k] for k in ("ids", "action", "field", "reason"))
    require(
        type(reason) is str
        and len(reason) <= 500
        and isinstance(ids, list)
        and all(type(i) is str for i in ids),
        "REPLY",
        "返回的说明或代号格式不受支持。",
    )
    if action == "abstain":
        raise Stop("ABSTAIN", "模型选择暂停，未生成修改提案。")
    base = {"ticket": view["ticket"], "reason": reason}
    if action == "ask":
        require(
            not ids and field in view["can_ask"] and field in FIELDS,
            "ASK_SCOPE",
            "只能请求本次允许补充的单个字段。",
        )
        return {**base, "kind": "ask", "field": field}
    aliases = {p["id"]: p for p in view["candidates"]}
    require(
        action == "select"
        and field == "none"
        and 0 < len(ids) <= 32
        and len(ids) == len(set(ids))
        and all(i in aliases and "value" in aliases[i] for i in ids),
        "REPLY",
        "建议包含未展示的器件、重复代号或缺失阻值。",
    )
    goal = view["task"]
    return {
        **base,
        "kind": "edit",
        "items": [
            {"id": i, "op": goal["op"], "old": aliases[i]["value"], "new": goal["target"]}
            for i in ids
        ],
    }


def decode_reply(view, payload):
    data = parse(payload, MAX_REPLY)
    require(
        isinstance(data, dict)
        and data.get("status") == "completed"
        and not data.get("error")
        and isinstance(data.get("output"), list),
        "INCOMPLETE",
        "模型没有给出完整结果。未生成提案。",
    )
    messages = []
    for part in data["output"]:
        require(
            isinstance(part, dict) and part.get("type") in ("reasoning", "message"),
            "REPLY",
            "不接受工具调用或未知类型。",
        )
        if part["type"] == "message":
            messages.append(part)
    require(
        len(messages) == 1 and messages[0].get("role") == "assistant", "REPLY", "需要一条模型回复。"
    )
    segments = messages[0].get("content")
    require(
        isinstance(segments, list)
        and len(segments) == 1
        and isinstance(segments[0], dict)
        and segments[0].get("type") == "output_text"
        and type(segments[0].get("text")) is str,
        "REPLY",
        "模型拒绝回答或响应结构异常。",
    )
    return make_proposal(view, parse(segments[0]["text"]))


def _post(body, key):
    # No URL from the project, model, environment or local policy. No redirect following.
    conn = http.client.HTTPSConnection(HOST, timeout=65, context=ssl.create_default_context())
    try:
        conn.request(
            "POST",
            ENDPOINT,
            body=body,
            headers={"Content-Type": "application/json", "Authorization": "Bearer " + key},
        )
        reply = conn.getresponse()
        require(reply.status == 200, "HTTP", "模型服务未成功响应，不自动重试。")
        return reply.read(MAX_REPLY + 1)
    except (OSError, http.client.HTTPException, ValueError, UnicodeError) as exc:
        raise Stop("NETWORK", "请求未完成，未自动重试。请先核对服务端使用记录。") from exc
    finally:
        conn.close()


def exchange(job, approved_hash, output):
    """CLI only. Caller must first inspect the full body and supply its digest."""
    body = request_bytes(job.task)
    require(request_hash(body) == approved_hash, "PREVIEW", "发送确认码与请求正文不一致。")
    output = fresh_output(output, job.scan.root)
    require(output.suffix == ".json", "OUTPUT", "提案输出须为新 JSON 文件。")
    require(job.scan.revision == job.task.board["revision"], "STALE", "工程已变，请重新确认。")
    key = os.environ.get("EDA_SHIELD_OPENAI_KEY", "")
    require(
        key and key.isascii() and key.isprintable() and not any(s.isspace() for s in key),
        "KEY",
        "未配置单独的 EDA_SHIELD_OPENAI_KEY。其他程序使用的密钥不会被读取。",
    )
    try:
        save(job.folder / "sent.private.json", {"payload_sha256": approved_hash})
    except FileExistsError as exc:
        raise Stop("SENT", "这次任务已尝试发送。不会重复请求。") from exc
    response = _post(body, key)
    proposal = decode_reply(parse(parse(body)["input"]), response)
    require(job.scan.revision == job.task.board["revision"], "STALE", "响应期间工程已变更。")
    decision = review(job.task, proposal, job.scan.revision)
    save(output, proposal)
    return decision
