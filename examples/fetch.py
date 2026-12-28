"""Download a pinned, public engineering data set for a reproducible offline review.

No third-party scripts, Git credentials or model APIs are used.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import tempfile
from pathlib import Path
from urllib.error import URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

from eda_shield.common import Stop, digest, load, require
from eda_shield.project import TYPES, fresh_output, inventory

SOURCES = load(Path(__file__).with_name("sources.json"))


def retrieve(info, name, expected):
    repo, ref = info["repo"], info["revision"]
    path = quote(info["prefix"] + name, safe="/")
    for url in (
        f"https://raw.githubusercontent.com/{repo}/{ref}/{path}",
        f"https://api.github.com/repos/{repo}/contents/{path}?ref={ref}",
    ):
        try:
            request = Request(
                url,
                headers={
                    "Accept": "application/vnd.github.raw+json",
                    "User-Agent": "eda-shield-public-fixtures",
                },
            )
            with urlopen(request, timeout=24) as response:
                data = response.read(8_000_001)
            if len(data) <= 8_000_000 and hashlib.sha256(data).hexdigest() == expected:
                return data
        except (OSError, URLError):
            continue
    raise Stop("FETCH", f"未取得校验一致的公开文件 {name}，请检查 GitHub 连接或按文档手动复制。")


def fetch(case, output):
    info = SOURCES[case]
    target = fresh_output(output)
    print(
        f"来源 https://github.com/{info['repo']}/tree/{info['revision']}/{info['prefix']}",
        flush=True,
    )
    with tempfile.TemporaryDirectory(prefix=".shield-sample-", dir=target.parent) as td:
        root = Path(td) / "data"
        for name, sha in info["files"].items():
            dest = (root / name).resolve()
            require(
                dest.is_relative_to(root) and dest.suffix in TYPES, "PATH", "样例路径或类型无效。"
            )
            data = retrieve(info, name, sha)
            dest.parent.mkdir(exist_ok=True, parents=True)
            with dest.open("xb") as stream:
                stream.write(data)
            print("已校验", name, flush=True)
        require(
            digest(inventory(root)) == info["inventory"] and not os.path.lexists(target),
            "SAMPLE",
            "样例校验失败或目标已存在。",
        )
        root.rename(target)
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="只下载固定版本的五个 EDA 数据文件并核对哈希")
    parser.add_argument("case", choices=tuple(SOURCES))
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        print("已保存到", fetch(args.case, args.output))
    except Stop as exc:
        raise SystemExit(f"{exc.code}  {exc.detail}") from None
