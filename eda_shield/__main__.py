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
    ui = commands.add_parser("ui", help="启动仅本机访问的中文复核台")
    ui.add_argument("--workspace", help="可选，已 prepare 的真实任务。省略则为演练")
    ui.add_argument("--out", help="真实任务交付到这个新目录。省略时只复核")
    ui.add_argument("--encoder", nargs="?", const="", help="启用可选本地语义模型，可指定本机目录")
    ui.add_argument("--no-open", action="store_true", help="不自动打开浏览器")
    ui.add_argument("--port", type=int, default=0)
    args = parser.parse_args(argv)
    try:
        if args.command == "ui":
            from .server import start

            return start(args)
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
