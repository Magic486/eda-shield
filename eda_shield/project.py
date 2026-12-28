"""Read only local, uncompressed, single-page JLCEDA Pro projects.

All vendor activity is on disposable copies. No traversals through links or junctions.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import stat
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from .common import load, parse, require

LIMIT = 256 * 1024 * 1024
TYPES = {".eprj3", ".esch2", ".ecfg", ".epcb2", ".epan2"}
PUBLIC_LIBRARY = "0819f05c4eef4c71ace90d822a990e87"


def plain(path):
    info = path.lstat()
    require(
        not stat.S_ISLNK(info.st_mode)
        and not (getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)
        and (stat.S_ISREG(info.st_mode) or stat.S_ISDIR(info.st_mode)),
        "LINK",
        "工程路径中含链接、重解析点或非常规文件。",
    )
    return info


def project_path(source):
    path = Path(source).absolute()
    plain(path)
    if path.is_file():
        require(path.suffix == ".eprj3", "PROJECT", "请选择工程目录或 .eprj3 清单。")
        path = path.parent
    plain(path)
    root = path.resolve(strict=True)
    require(root.parent != root, "PROJECT", "请选择独立的工程文件夹。")
    return root


def inventory(root):
    """Return the complete file manifest, refusing mixed project/code directories."""
    out, total = {}, 0
    plain(root)
    pending = [root]
    while pending:
        for path in pending.pop().iterdir():
            info = plain(path)
            key = path.relative_to(root).as_posix()
            if stat.S_ISDIR(info.st_mode):
                require(
                    len(path.relative_to(root).parts) <= 5 and path.name != ".git",
                    "FOLDER",
                    "请用仅含 EDA 数据的独立目录。",
                )
                pending.append(path)
                continue
            require(
                path.suffix in TYPES and info.st_nlink == 1,
                "FILE_TYPE",
                "不支持的文件类型或硬链接。仅复制工程数据到独立目录再试。",
            )
            total += info.st_size
            require(total <= LIMIT and len(out) < 500, "SIZE", "工程超过首版大小限制。")
            with path.open("rb") as f:
                out[key] = hashlib.file_digest(f, "sha256").hexdigest()
    return out


def fresh_output(path, *sources):
    """Return a new path. Do not silently move existing outputs or create inside an input."""
    requested = Path(path).absolute()
    require(not os.path.lexists(requested), "EXISTS", "输出已存在，请使用新目录。")
    out = requested.parent.resolve(strict=True) / requested.name
    require(
        out.parent.is_dir() and out.name not in ("", ".", "..") and not os.path.lexists(out),
        "OUTPUT",
        "输出需要已有的父目录。",
    )
    for source in sources:
        root = Path(source).resolve()
        require(
            not out.is_relative_to(root) and not root.is_relative_to(out),
            "OVERLAP",
            "输入、工作区和输出必须相互独立。",
        )
    return out


@contextmanager
def sandbox(root, before, parent=None):
    parent = Path(parent or tempfile.gettempdir()).resolve()
    require(not parent.is_relative_to(root), "OVERLAP", "临时目录不可放在原工程内。")
    with tempfile.TemporaryDirectory(prefix=".shield-", dir=parent) as td:
        copy = Path(td) / "project"
        copy.mkdir()
        for name in before:
            src, dst = root / name, copy / name
            plain(src)
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)
        require(inventory(copy) == before, "STALE", "复制期间输入发生变化。")
        try:
            yield copy
        finally:
            require(inventory(root) == before, "STALE", "操作期间原工程发生变化，旧审批作废。")


@dataclass(frozen=True)
class Page:
    manifest: Path
    file: Path
    schematic: str
    page: str
    uuid: str
    refs: dict
    devices: dict

    def args(self):
        return {
            "schematic": self.schematic,
            "page": self.page,
            "uuid": self.uuid,
            "refs": self.refs,
        }


def read_page(root):
    files = list(root.rglob("*.eprj3"))
    require(
        len(files) == 1 and files[0].parent == root, "PROJECT", "需要且仅支持一份根目录工程清单。"
    )
    manifest = files[0]
    profile = load(manifest, 8_000_000)["profile"]
    sheets, sch = profile["sheets"], profile["schematics"]
    pages = list(root.rglob("*.esch2"))
    require(
        len(sheets) == len(sch) == len(pages) == 1,
        "MULTIPAGE",
        "首版只处理单张原理图，跨页工程请保留给人工复核。",
    )
    pid, sheet = next(iter(sheets.items()))
    schematic = sch[sheet["schematic_uuid"]]["name"]
    page = sheet["title"]
    file = pages[0]
    require(
        file.relative_to(root).parts == ("sch", schematic, page + ".esch2")
        and re.fullmatch("[0-9a-fA-F]{16,32}", pid)
        and sheet["uuid"] == pid,
        "PAGE",
        "图页信息与工程清单不一致。",
    )
    refs, devices = {}, {}
    kind = uid = None
    count = 0
    with file.open(encoding="utf-8-sig") as stream:
        for raw in stream:
            if not raw.strip():
                continue
            h, sep, payload = raw.rstrip("\r\n").partition("||")
            # Some Pro versions omit the trailing delimiter on the final record.
            require(
                sep and (payload.endswith("|") or not raw.endswith("\n")),
                "FORMAT",
                "不支持的原理图记录。",
            )
            body = payload.removesuffix("|")
            header = parse(h)
            if header["type"] == "DOCHEAD":
                data = parse(body)
                kind, uid = data["docType"], data.get("uuid")
                if kind == "SCH_PAGE":
                    count += 1
                    require(uid == pid, "PAGE", "清单与图页 ID 不一致。")
            elif kind == "DEVICE" and header["type"] == "META":
                meta = parse(body, 2_000_000)
                if (meta.get("source") or "").split("|")[-1] == PUBLIC_LIBRARY:
                    devices[uid] = meta["title"]
            elif kind == "SCH_PAGE" and header["type"] == "ATTR":
                data = parse(body or "null", 8_000_000)
                if data and data.get("key") == "Designator" and data.get("value"):
                    ref, primitive = data["value"], data["parentId"]
                    require(
                        isinstance(ref, str)
                        and re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*[0-9]", ref)
                        and ref not in refs
                        and primitive not in refs.values()
                        and re.fullmatch(r"[A-Za-z0-9_-]{2,64}", primitive),
                        "IDENTITY",
                        "存在不支持的位号、重号或重复标识。",
                    )
                    refs[ref] = primitive
    require(count == 1 and 0 < len(refs) <= 256, "PAGE", "找不到唯一图页或器件数超过 256。")
    return Page(manifest, file, schematic, page, pid, refs, devices)
