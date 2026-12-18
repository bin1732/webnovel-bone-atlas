"""扫描境界体系：产出 scan 层 / 合成权威 / 校验。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _bootstrap  # noqa: E402,F401
from novel_atlas.core.runtime import run_entry  # noqa: E402

from novel_atlas.cli.parser import add_hidden_book, add_hidden_json, add_json_flag  # noqa: E402

SCRIPT = "realms"

SUBCOMMANDS = (
    ("scan", "只扫描并打印报告（默认，不写文件）"),
    ("write", "扫描 → realms.scan.json → 合成 realms.json"),
    ("synthesize", "只按 scan + overrides 重新合成 realms.json"),
    ("review", "按可疑度列出待确认项与低置信候选"),
    ("check", "分级校验 realms.json"),
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="扫描境界体系：产出 scan 层 / 合成权威 / 校验",
        epilog="不带子命令时等同 scan（只打印，不写文件）。")
    parser.add_argument("--book", metavar="DIR", help="书目录（含 atlas/ / chapters/ / out/）")
    add_json_flag(parser)
    subparsers = parser.add_subparsers(dest="command")
    for name, help_text in SUBCOMMANDS:
        sub = subparsers.add_parser(name, help=help_text)
        if name == "check":
            sub.add_argument("spec", nargs="?", help="体系文件路径（相对书目录或绝对路径）")
        add_hidden_book(sub)
        add_hidden_json(sub)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    from novel_atlas.realms import run_realms
    return run_realms(args, SCRIPT, parser)


if __name__ == "__main__":
    raise SystemExit(run_entry(main, SCRIPT))
