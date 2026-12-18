"""抽取批次校验（单批或全部批次）。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _bootstrap  # noqa: E402,F401

from novel_atlas.cli.parser import add_json_flag  # noqa: E402
from novel_atlas.core.runtime import run_entry  # noqa: E402

SCRIPT = "lint_batch"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="抽取批次校验（单批或全部批次）")
    parser.add_argument("--book", required=True, metavar="DIR",
                        help="书目录（含 atlas/ / chapters/ / out/）")
    scope = parser.add_mutually_exclusive_group(required=True)
    scope.add_argument("--batch", metavar="BATCH", help="批次名（batch-08）或批次文件路径")
    scope.add_argument("--all", action="store_true",
                       help="校验书目录 out/ 下所有 batch-*.json（逐批 + 跨批一致性）")
    parser.add_argument("--no-log", action="store_true",
                        help="不往 out/failures.jsonl 追加失败记录（调试用）")
    add_json_flag(parser)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    from novel_atlas.lint import run_lint_batch
    return run_lint_batch(args, SCRIPT)


if __name__ == "__main__":
    raise SystemExit(run_entry(main, SCRIPT))
