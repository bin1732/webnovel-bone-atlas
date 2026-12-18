"""按章投影独立数据副本（自动校验）。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _bootstrap  # noqa: E402,F401
from novel_atlas.core.runtime import run_entry  # noqa: E402

from novel_atlas.core.contracts import TEXT_SAFETY_MODES  # noqa: E402

SCRIPT = "project"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="按章投影独立数据副本（自动校验）")
    parser.add_argument("--book", required=True, metavar="DIR",
                        help="书目录（含 atlas/ / chapters/ / out/）")
    parser.add_argument("--cutoff", required=True, type=int, metavar="CUTOFF", help="冻结到第 N 章")
    parser.add_argument("--out", metavar="OUT", help="输出目录（默认 <book>/project-<N>）")
    parser.add_argument("--name", metavar="NAME",
                        help="另存一份单文件 JSON 到输出目录（如 book.json）；默认只出 atlas/")
    parser.add_argument("--text", choices=TEXT_SAFETY_MODES,
                        help="safe=优先安全简介并标记老数据；strict=隐藏无安全版的简介；raw=不处理")
    parser.add_argument("--skip-validate", action="store_true", help="校验出错也写出产物")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    from novel_atlas.project import run_project
    return run_project(args, SCRIPT)


if __name__ == "__main__":
    raise SystemExit(run_entry(main, SCRIPT))
