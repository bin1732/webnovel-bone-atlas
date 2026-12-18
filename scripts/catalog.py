"""从已写批次生成权威实体/伏笔目录，供后续批次复用 id。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _bootstrap  # noqa: E402,F401

from novel_atlas.cli.parser import add_json_flag  # noqa: E402
from novel_atlas.core.runtime import run_entry  # noqa: E402

SCRIPT = "catalog"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="从已写批次生成权威实体/伏笔目录，供后续批次复用 id")
    parser.add_argument("--book", required=True, metavar="DIR",
                        help="书目录（含 atlas/ / chapters/ / out/）")
    parser.add_argument("--before", metavar="BEFORE",
                        help="只读入该批次之前的批次（如 batch-07）；默认读全部")
    parser.add_argument("--out", metavar="OUT", help="写入文件（默认打印到 stdout）")
    add_json_flag(parser)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    from novel_atlas.merge.catalog import run_catalog
    return run_catalog(args, SCRIPT)


if __name__ == "__main__":
    raise SystemExit(run_entry(main, SCRIPT))
