"""输出地图 M0–M4 成熟度分级。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _bootstrap  # noqa: E402,F401
from novel_atlas.core.runtime import run_entry  # noqa: E402

SCRIPT = "map_levels"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="输出地图 M0–M4 成熟度分级")
    parser.add_argument("--book", required=True, metavar="DIR",
                        help="书目录（含 atlas/ / chapters/ / out/）")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    from novel_atlas.map.levels import run_map_levels
    return run_map_levels(args, SCRIPT)


if __name__ == "__main__":
    raise SystemExit(run_entry(main, SCRIPT))
