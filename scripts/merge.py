"""把抽取批次合并为 atlas/ 切片。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _bootstrap  # noqa: E402,F401

from novel_atlas.cli.parser import add_json_flag  # noqa: E402
from novel_atlas.core.runtime import run_entry  # noqa: E402

SCRIPT = "merge"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="把抽取批次合并为 atlas/ 切片",
        epilog="书名/作者/题材/平台/状态写在 <book>/meta.json，只需第一次传；"
               "命令行传了就是本次覆盖，并写回 meta.json。")
    parser.add_argument("--book", required=True, metavar="DIR",
                        help="书目录（含 atlas/ / chapters/ / out/）")
    parser.add_argument("--title", metavar="TITLE", help="覆盖书名（默认 meta.json → 源文件名）")
    parser.add_argument("--author", metavar="AUTHOR", help="覆盖作者（默认 meta.json → 源文件名）")
    parser.add_argument("--genre", metavar="GENRE", help="覆盖题材（默认 meta.json，再默认 未标注）")
    parser.add_argument("--platform", metavar="PLATFORM", help="覆盖平台（默认 meta.json）")
    parser.add_argument("--status", metavar="STATUS",
                        help="完结 / 连载中 / 太监（默认 meta.json，再默认 完结）")
    parser.add_argument("--elapsed", type=int, default=0, metavar="ELAPSED",
                        help="处理耗时（秒），写入 meta.elapsed_sec")
    parser.add_argument("--allow-lint-errors", action="store_true",
                        help="批次校验有 error 也强行合并（不推荐）")
    add_json_flag(parser)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    from novel_atlas.merge.pipeline import run_merge
    return run_merge(args, SCRIPT)

if __name__ == "__main__":
    raise SystemExit(run_entry(main, SCRIPT))
