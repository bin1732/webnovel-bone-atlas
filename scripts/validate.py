"""校验 atlas 档案的契约与剧情一致性。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _bootstrap  # noqa: E402,F401

from novel_atlas.cli.parser import add_json_flag  # noqa: E402
from novel_atlas.core.runtime import run_entry  # noqa: E402

SCRIPT = "validate"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="校验 atlas 档案的契约与剧情一致性")
    parser.add_argument("--book", required=True, metavar="DIR",
                        help="书目录（含 atlas/ / chapters/ / out/）")
    add_json_flag(parser)
    parser.add_argument("--strict", action="store_true", help="警告也按失败处理")
    parser.add_argument("--first-ch", action="store_true",
                        help="用 chapters/ 原文反查地点首现章，报告与 first_ch 不一致的候选")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    from novel_atlas.validate import run_validate
    return run_validate(args, SCRIPT)


if __name__ == "__main__":
    raise SystemExit(run_entry(main, SCRIPT))
