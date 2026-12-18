"""世界模型版本快照 / 快照对比。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _bootstrap  # noqa: E402,F401
from novel_atlas.core.runtime import run_entry  # noqa: E402

SCRIPT = "snapshot"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="世界模型版本快照 / 快照对比")
    parser.add_argument("--book", metavar="DIR", help="书目录（快照写到 <book>/versions/）")
    parser.add_argument("--label", metavar="LABEL",
                        help="快照标签，之后靠它认版本（如 before-merge）；不给用时间戳")
    parser.add_argument("--diff", nargs=2, metavar=("A", "B"),
                        help="比较两份快照，不读书目录")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    from novel_atlas.snapshot import run_snapshot
    return run_snapshot(args, SCRIPT, parser)


if __name__ == "__main__":
    raise SystemExit(run_entry(main, SCRIPT))
