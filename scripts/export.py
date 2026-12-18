"""把 atlas/ 导出成 CSV / Markdown / 静态站。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _bootstrap  # noqa: E402,F401
from novel_atlas.core.runtime import run_entry  # noqa: E402

from novel_atlas.core.contracts import EXPORT_FORMATS  # noqa: E402

SCRIPT = "export"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="把 atlas/ 导出成 CSV / Markdown / 静态站")
    parser.add_argument("--book", required=True, metavar="DIR",
                        help="书目录（含 atlas/ / chapters/ / out/）")
    parser.add_argument("--format", required=True, choices=EXPORT_FORMATS,
                        help="导出格式：fs 原始分文件 / md / csv / single 单页 / site 站点 / all\n全导")
    parser.add_argument("--out", metavar="OUT", help="输出目录（默认 <book>/export）")
    parser.add_argument("--allow-stale", action="store_true",
                        help="atlas 比 out/batch-*.json 旧时仍导出（不推荐：导出物会与批次不一致）")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    from novel_atlas.export import run_export
    return run_export(args, SCRIPT)


if __name__ == "__main__":
    raise SystemExit(run_entry(main, SCRIPT))
