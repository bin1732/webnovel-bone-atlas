"""把整本小说切成章节文件（写入书目录）。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _bootstrap  # noqa: E402,F401

from novel_atlas.cli.parser import add_json_flag  # noqa: E402
from novel_atlas.core.runtime import run_entry  # noqa: E402

SCRIPT = "chunk"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="把整本小说切成章节文件（写入书目录）")
    parser.add_argument("--book", required=True, metavar="DIR",
                        help="书目录（不存在会自动创建）")
    parser.add_argument("--src", required=True, metavar="SRC",
                        help="原文文件（.txt / .md / .epub）")
    parser.add_argument("--limit", type=int, metavar="LIMIT",
                        help="只保留前 N 章（--range ch1-chN 的简写，两者不能同时用）")
    parser.add_argument("--range", dest="range", metavar="CHAPTER_RANGE",
                        help="只保留指定章段，如 ch1-ch50 / ch50- / -ch50")
    parser.add_argument("--min-chars", type=int, metavar="MIN_CHARS",
                        help="少于这么多字的章直接丢弃（默认 300；短篇/样章用 0）")
    parser.add_argument("--mode", metavar="MODE",
                        help="强制指定模式名，跳过自动探测")
    parser.add_argument("--quiet", action="store_true",
                        help="不打印逐章明细，只留最终统计")
    add_json_flag(parser)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    from novel_atlas.chunking.write import run_chunk
    return run_chunk(args, SCRIPT)


if __name__ == "__main__":
    raise SystemExit(run_entry(main, SCRIPT))
