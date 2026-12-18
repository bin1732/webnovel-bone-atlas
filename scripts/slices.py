"""按域查看 atlas 切片。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _bootstrap  # noqa: E402,F401
from novel_atlas.core.runtime import run_entry  # noqa: E402

from novel_atlas.cli.parser import add_hidden_book, add_hidden_json, add_json_flag  # noqa: E402
from novel_atlas.core.contracts import SLICE_NAMES  # noqa: E402

SCRIPT = "slices"

SUBCOMMANDS = (
    ("list", "列出切片及条数"),
    ("check", "核对 manifest 与切片内容；有 data.json 时同时比对条数"),
    ("migrate", "把旧 data.json 转成 atlas/ 并删除该文件"),
    ("read", "读取一个切片，支持过滤与字段裁剪"),
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="按域查看 atlas 切片")
    parser.add_argument("--book", metavar="DIR", help="书目录（含 atlas/ 切片）")
    add_json_flag(parser)
    subparsers = parser.add_subparsers(dest="command")
    for name, help_text in SUBCOMMANDS:
        sub = subparsers.add_parser(name, help=help_text)
        if name == "migrate":
            sub.add_argument("--keep-legacy", action="store_true",
                             help="迁移后保留 data.json（默认删除）")
            sub.add_argument("--force", action="store_true",
                             help="书目录已有 out/batch-*.json 时仍按 data.json 重建 atlas（不推荐）")
        if name == "read":
            sub.add_argument("slice", choices=SLICE_NAMES, help="要读取的切片名")
            sub.add_argument("--ids", metavar="IDS", help="逗号分隔的 id；chapters 用章号")
            sub.add_argument("--names", metavar="NAMES", help="逗号分隔的名称")
            sub.add_argument("--range", dest="range", metavar="CHAPTER_RANGE",
                             help="章范围，如 1-50；按 first_ch/plant_ch/ch 过滤")
            sub.add_argument("--fields", metavar="FIELDS",
                             help="逗号分隔的字段；不传用该切片默认字段")
            sub.add_argument("--limit", type=int, metavar="LIMIT",
                             help="最多输出条数，0 表示不限")
        add_hidden_book(sub)
        add_hidden_json(sub)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    from novel_atlas.core.store import run_slices
    return run_slices(args, SCRIPT, parser)


if __name__ == "__main__":
    raise SystemExit(run_entry(main, SCRIPT))
