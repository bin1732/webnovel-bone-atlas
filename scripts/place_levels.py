"""检查/推导/审计地点 L1–L4 与 branch。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _bootstrap  # noqa: E402,F401
from novel_atlas.core.runtime import run_entry  # noqa: E402

from novel_atlas.cli.parser import add_hidden_book, add_hidden_json, add_json_flag  # noqa: E402

SCRIPT = "place_levels"

SUBCOMMANDS = (
    ("check", "只体检，有地点定不了级退出码 1（默认）"),
    ("write", "把可推导的 level/branch 写回 atlas/"),
    ("audit", "辅助审计：导出树、结构问题与简介里的地点线索（只读，不判定父级）"),
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="检查/推导/审计地点 L1–L4 与 branch",
        epilog="不带子命令时等同 check（只读，不改 atlas/）。")
    parser.add_argument("--book", metavar="DIR", help="书目录（含 atlas/ / chapters/ / out/）")
    add_json_flag(parser)
    subparsers = parser.add_subparsers(dest="command")
    for name, help_text in SUBCOMMANDS:
        sub = subparsers.add_parser(name, help=help_text)
        if name == "check":
            sub.add_argument("--report", metavar="REPORT", help="把逐条推导过程写成 markdown")
            sub.add_argument("--quiet", action="store_true", help="不打印逐条清单，只看退出码")
        elif name == "write":
            sub.add_argument("--report", metavar="REPORT", help="把逐条推导过程写成 markdown")
        elif name == "audit":
            sub.add_argument("--report", metavar="REPORT", help="把树、问题和简介线索写成 markdown")
            sub.add_argument("--quiet", action="store_true", help="只打印统计，不逐条列出")
        add_hidden_book(sub)
        add_hidden_json(sub)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    from novel_atlas.places.levels import run_place_levels
    return run_place_levels(args, SCRIPT, parser)


if __name__ == "__main__":
    raise SystemExit(run_entry(main, SCRIPT))
