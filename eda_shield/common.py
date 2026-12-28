"""Shared validation and deterministic JSON. Only error codes go to untrusted peers."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any


class Stop(Exception):
    """A fail-closed result. The detail is strictly for the local operator."""

    def __init__(self, code: str, detail: str):
        super().__init__(detail)
        self.code = code
        self.detail = detail


def require(ok: Any, code: str, detail: str) -> None:
    if not ok:
        raise Stop(code, detail)


def shape(obj, required, optional=(), code="SCHEMA"):
    require(
        isinstance(obj, dict) and set(required) <= obj.keys() <= set(required) | set(optional),
        code,
        "缺少必要字段或出现未允许的字段。",
    )


def parse(data: str | bytes, limit=65536):
    """Reject ambiguous duplicate keys, non-finite numbers and unpaired surrogates."""

    def unique(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, "DUPLICATE_KEY", "JSON 中出现重复字段。")
            result[key] = value
        return result

    def invalid(_):
        raise Stop("JSON", "数字格式无效。")

    try:
        if isinstance(data, str):
            data = data.encode("utf-8")
        require(len(data) <= limit, "TOO_LARGE", "输入超过本次任务允许的大小。")
        value = json.loads(
            data.decode("utf-8-sig"), object_pairs_hook=unique, parse_constant=invalid
        )
        canonical(value)  # validate UTF-8 and numbers including 1e999
        return value
    except (UnicodeError, ValueError, RecursionError, TypeError) as exc:
        raise Stop("JSON", "请提供一个有效的 UTF-8 JSON 文件。") from exc


def load(path, limit=65536):
    with Path(path).open("rb") as stream:
        return parse(stream.read(limit + 1), limit)


def canonical(obj):
    return json.dumps(
        obj, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")


def digest(obj):
    return hashlib.sha256(canonical(obj)).hexdigest()


def pretty(obj):
    return json.dumps(obj, ensure_ascii=False, allow_nan=False, indent=2) + "\n"


def save(path, obj):
    """Never overwrite an operator file. Use only in a fresh private directory."""
    with Path(path).open("x", encoding="utf-8", newline="\n") as file:
        file.write(pretty(obj))
