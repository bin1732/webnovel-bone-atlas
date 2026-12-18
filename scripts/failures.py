"""失败样本台账（lint 拒绝过什么、错在哪）。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _bootstrap  # noqa: E402,F401
from novel_atlas.core.runtime import run_entry  # noqa: E402

from novel_atlas.cli.parser import add_hidden_book, add_hidden_json, add_json_flag  # noqa: E402

SCRIPT = "failures"

SUBCOMMANDS = (
    ("stats", "按错误码/批次汇总失败分布"),
    ("list", "逐条列出失败记录"),
    ("export", "导出按错误码分组的 markdown 清单"),
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="失败样本台账（lint 拒绝过什么、错在哪）")
    parser.add_argument("--book", metavar="DIR", help="书目录（含 atlas/ / chapters/ / out/）")
    add_json_flag(parser)
    subparsers = parser.add_subparsers(dest="command")
    for name, help_text in SUBCOMMANDS:
        sub = subparsers.add_parser(name, help=help_text)
        if name == "list":
            sub.add_argument("--code", metavar="CODE", help="只看某个错误码")
            sub.add_argument("--batch", metavar="BATCH", help="只看某个批次")
            sub.add_argument("--limit", type=int, metavar="LIMIT",
                             help="最多显示多少条（默认 20，0 = 全部）")
        elif name == "export":
            sub.add_argument("--out", metavar="OUT", help="输出路径（默认 <书>/out/failures.md）")
        add_hidden_book(sub)
        if name != "export":
            add_hidden_json(sub)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    from novel_atlas.failures import run_failures
    return run_failures(args, SCRIPT, parser)


if __name__ == "__main__":
    raise SystemExit(run_entry(main, SCRIPT))
