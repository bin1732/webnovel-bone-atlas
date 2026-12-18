"""伏笔提及追踪（沉默时长 / 状态重算）。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _bootstrap  # noqa: E402,F401
from novel_atlas.core.runtime import run_entry  # noqa: E402

from novel_atlas.cli.parser import add_hidden_book, add_hidden_json, add_json_flag  # noqa: E402

SCRIPT = "mentions"

SUBCOMMANDS = (
    ("scan", "生成 mentions.json（默认，不改 atlas/）"),
    ("report", "扫描后打印沉默时长统计"),
    ("apply", "把重算后的提及状态写回 atlas/"),
    ("places", "反查地点首现章，产出 place-first-check.json"),
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="伏笔提及追踪（沉默时长 / 状态重算）",
        epilog="不带子命令时等同 scan（只生成 mentions.json，不改 atlas/）。")
    parser.add_argument("--book", metavar="DIR", help="书目录（含 atlas/ 与 chapters/）")
    add_json_flag(parser)
    subparsers = parser.add_subparsers(dest="command")
    for name, help_text in SUBCOMMANDS:
        sub = subparsers.add_parser(name, help=help_text)
        if name == "report":
            sub.add_argument("--min-silent", type=int, metavar="MIN_SILENT",
                             help="只列沉默超过这么多章的（默认 50）")
        add_hidden_book(sub)
        add_hidden_json(sub)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    from novel_atlas.mentions import run_mentions
    return run_mentions(args, SCRIPT, parser)


if __name__ == "__main__":
    raise SystemExit(run_entry(main, SCRIPT))
