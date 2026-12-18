"""在分章原文里定位关键词并回坐标。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _bootstrap  # noqa: E402,F401
from novel_atlas.core.runtime import run_entry  # noqa: E402

from novel_atlas.cli.parser import SEEK_JSON_FLAG_HELP  # noqa: E402

SCRIPT = "seek"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="在分章原文里定位关键词并回坐标")
    parser.add_argument("--book", required=True, metavar="DIR",
                        help="书目录（含 atlas/ / chapters/ / out/）")
    parser.add_argument("--keyword", required=True, metavar="KEYWORD", help="要找的词或句子")
    parser.add_argument("--context", type=int, metavar="CONTEXT", help="命中段前后各取几段")
    parser.add_argument("--limit", type=int, metavar="LIMIT", help="最多返回多少处命中")
    parser.add_argument("--chapter-range", metavar="CHAPTER_RANGE", help="如 50-100")
    parser.add_argument("--ignore-case", action="store_true", help="英文忽略大小写")
    parser.add_argument("--json", action="store_true", help=SEEK_JSON_FLAG_HELP)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    from novel_atlas.seek import run_seek
    return run_seek(args, SCRIPT)


if __name__ == "__main__":
    raise SystemExit(run_entry(main, SCRIPT))
