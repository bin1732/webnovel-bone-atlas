"""按段号预览章节正文。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _bootstrap  # noqa: E402,F401
from novel_atlas.core.runtime import run_entry  # noqa: E402

SCRIPT = "preview"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="按段号预览章节正文")
    parser.add_argument("--book", required=True, metavar="DIR",
                        help="书目录（含 atlas/ / chapters/ / out/）")
    parser.add_argument("--ch", metavar="CH", help="章号或范围：1-10、7、1,3,5-8（默认 1-10）")
    parser.add_argument("--chars", type=int, metavar="CHARS",
                        help="每段最多显示多少字，0 表示全文（默认 80）")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    from novel_atlas.preview import run_preview
    return run_preview(args, SCRIPT)


if __name__ == "__main__":
    raise SystemExit(run_entry(main, SCRIPT))
