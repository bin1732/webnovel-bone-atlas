"""生成疑点索引 anomalies.json。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _bootstrap  # noqa: E402,F401
from novel_atlas.core.runtime import run_entry  # noqa: E402

SCRIPT = "anomalies"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="生成疑点索引 anomalies.json")
    parser.add_argument("--book", required=True, metavar="DIR",
                        help="书目录（含 atlas/ / chapters/ / out/）")
    parser.add_argument("--out", metavar="OUT", help="输出目录（默认书目录）")
    parser.add_argument("--live", type=int, metavar="LIVE",
                        help="把第 N 章当作当前章，用于算伏笔沉默时长；不给就用档案里最大的章")
    parser.add_argument("--cutoff", type=int, metavar="CUTOFF",
                        help="只保留证据不晚于第 N 章的疑点，并按 N 作为 live 章")
    parser.add_argument("--list", action="store_true", help="打印疑点清单")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    from novel_atlas.anomalies import run_anomalies
    return run_anomalies(args, SCRIPT)


if __name__ == "__main__":
    raise SystemExit(run_entry(main, SCRIPT))
