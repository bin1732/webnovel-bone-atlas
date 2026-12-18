"""旧版 realms.json → v3（只搬结构，不重扫）。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _bootstrap  # noqa: E402,F401
from novel_atlas.core.runtime import run_entry  # noqa: E402

SCRIPT = "migrate_realms"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="旧版 realms.json → v3（只搬结构，不重扫）")
    parser.add_argument("--book", required=True, metavar="DIR",
                        help="书目录（含旧版 realms.json）")
    parser.add_argument("--family-name", metavar="FAMILY_NAME",
                        help="旧文件没有体系信息，先并成一个可比域；名字可在这里指定")
    parser.add_argument("--dry-run", action="store_true", help="只打印映射，不写文件")
    parser.add_argument("--json", action="store_true", help="输出机器可读结果")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    from novel_atlas.realms.migrate import run_migrate_realms
    return run_migrate_realms(args, SCRIPT)


if __name__ == "__main__":
    raise SystemExit(run_entry(main, SCRIPT))
