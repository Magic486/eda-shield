"""Run from a checkout with python -m eda_shield."""

import argparse
import csv
import sys

from . import __version__
from . import commands as cli
from .common import Stop, pretty
from .examples import CASES, play


def main(argv=None):
    parser = argparse.ArgumentParser(prog="eda-shield", description="私有原理图局部授权与改版复核")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(required=True, dest="command")
    demo = commands.add_parser("demo", help="离线运行自制样例，不调用模型或 EDA")
    demo.add_argument("case", choices=(*CASES, "all"), nargs="?", default="all")
    demo.add_argument("--json", action="store_true", help="显示局部视图、预设提案及本机判断")
    cli.add_commands(commands)
    args = parser.parse_args(argv)
    try:
        if args.command == "demo":
            results = [play(case) for case in (CASES if args.case == "all" else [args.case])]
            if args.json:
                print(pretty(results), end="")
            else:
                print("自制样板 · 预设提案 · 纯离线演练 · 无实际工程写入")
                for result in results:
                    decision = result["local"]
                    print(f"{result['case']:10} {decision['code']:16} {decision['detail']}")
                    if "simulated_copy" in result:
                        print("模拟副本", result["simulated_copy"])
            return 0
        return cli.run(args)
    except Stop as exc:
        print(f"{exc.code}  {exc.detail}", file=sys.stderr)
        return 2
    except (
        OSError,
        UnicodeError,
        KeyError,
        TypeError,
        ValueError,
        IndexError,
        csv.Error,
        AttributeError,
    ):
        print("INPUT  文件或数据无效，无法完成。请检查工程、路径与 JSON 格式。", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
