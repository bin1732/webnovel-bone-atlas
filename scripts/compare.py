"""两本书横向比节奏、伏笔与设定规模。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _bootstrap  # noqa: E402,F401
from novel_atlas.core.runtime import run_entry  # noqa: E402

SCRIPT = "compare"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="两本书横向比节奏、伏笔与设定规模")
    parser.add_argument("--book-a", required=True, metavar="DIR", help="第一本书的书目录")
    parser.add_argument("--book-b", required=True, metavar="DIR", help="第二本书的书目录")
    parser.add_argument("--out", metavar="OUT", help="输出目录（默认 output/_compare/）")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    from novel_atlas.compare import run_compare
    return run_compare(args, SCRIPT)


if __name__ == "__main__":
    raise SystemExit(run_entry(main, SCRIPT))
