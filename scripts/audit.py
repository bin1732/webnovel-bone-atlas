"""疑点复核：标记已核实 / 误报，可选联网核对。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _bootstrap  # noqa: E402,F401
from novel_atlas.core.runtime import run_entry  # noqa: E402

from novel_atlas.cli.parser import add_hidden_book, add_hidden_json, add_json_flag  # noqa: E402
from novel_atlas.core.contracts import CONFIDENCE_LEVELS, SEVERITIES  # noqa: E402

SCRIPT = "audit"

VERDICT_STATUSES = ("verified", "rejected", "pending")

SUBCOMMANDS = (
    ("stats", "按严重度 / 置信度 / 规则汇总（默认，只读）"),
    ("list", "逐条列出疑点，可筛选"),
    ("show", "打印单条疑点的完整 JSON 与复核记录"),
    ("mark", "标记疑点（写入 <book>/review/，不改 atlas/）"),
    ("web-plan", "生成待联网核对的问题清单"),
    ("web-report", "把外部线索汇总成 review/web-leads.md"),
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="疑点复核：标记已核实 / 误报，可选联网核对",
        epilog="不带子命令时等同 stats（只读）。每个子命令只接受自己那几个参数，"
               "看 audit.py <子命令> --help。")
    parser.add_argument("--book", metavar="DIR", help="书目录（含 atlas/ / chapters/ / out/）")
    add_json_flag(parser)
    subparsers = parser.add_subparsers(dest="command")
    for name, help_text in SUBCOMMANDS:
        sub = subparsers.add_parser(name, help=help_text)
        if name == "list":
            sub.add_argument("--kind", metavar="KIND",
                             help="只看某条规则，如 timeline / name_conflict")
            sub.add_argument("--severity", choices=SEVERITIES, help="只看该严重度")
            sub.add_argument("--confidence", choices=CONFIDENCE_LEVELS, help="只看该置信度")
            sub.add_argument("--limit", type=int, metavar="LIMIT", help="最多列 N 条（默认全部）")
        elif name == "show":
            sub.add_argument("--id", required=True, metavar="ID", help="疑点 id，如 an_0007")
        elif name == "mark":
            sub.add_argument("--id", required=True, metavar="ID", help="疑点 id")
            sub.add_argument("--status", choices=VERDICT_STATUSES,
                             help="核实结果（默认 verified）")
            sub.add_argument("--note", metavar="NOTE", help="复核备注")
        elif name == "web-plan":
            sub.add_argument("--limit", type=int, metavar="LIMIT",
                             help="清单一共提多少个问题（默认 24）")
        elif name == "web-report":
            sub.add_argument("--leads", metavar="LEADS",
                             help="外部线索 JSON（默认 <book>/review/web-leads.json）")
        add_hidden_book(sub)
        add_hidden_json(sub)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    from novel_atlas.review import run_audit
    return run_audit(args, SCRIPT, parser)


if __name__ == "__main__":
    raise SystemExit(run_entry(main, SCRIPT))
