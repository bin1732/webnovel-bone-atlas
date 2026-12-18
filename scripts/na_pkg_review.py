"""复核域：疑点结论与联网线索，以及复核入口的执行体。

复核只读疑点索引，结论写到复核目录，绝不修改档案。
"""

from __future__ import annotations

import sys
from pathlib import Path

from novel_atlas.core.book import anomalies_file, book_of, emit_json, read_json
from novel_atlas.core.store import ALL_DOMAINS, AtlasStore
from novel_atlas.review.verdicts import (
    VERDICT_FILE,
    cmd_list,
    cmd_mark,
    cmd_show,
    cmd_stats,
    load_report,
    load_verdicts,
)
from novel_atlas.review.web import (
    build_web_questions,
    cmd_web_plan,
    cmd_web_report,
    validate_web_leads,
)

__all__ = [
    "VERDICT_FILE", "build_web_questions", "cmd_list", "cmd_mark", "cmd_show",
    "cmd_stats", "cmd_web_plan", "cmd_web_report", "load_report", "load_verdicts",
    "validate_web_leads", "run_audit",
]

# 各子命令参数的缺省值：入口只声明参数形态，语义缺省在这里统一落。
TEXT_DEFAULTS = (("kind", ""), ("severity", ""), ("confidence", ""),
                 ("note", ""), ("leads", ""))
LIST_LIMIT_DEFAULT = 0
PLAN_LIMIT_DEFAULT = 24
MARK_STATUS_DEFAULT = "verified"


def _apply_defaults(args, command: str) -> None:
    for name, fallback in TEXT_DEFAULTS:
        if getattr(args, name, None) is None:
            setattr(args, name, fallback)
    if getattr(args, "limit", None) is None:
        args.limit = PLAN_LIMIT_DEFAULT if command == "web-plan" else LIST_LIMIT_DEFAULT
    if getattr(args, "status", None) is None:
        args.status = MARK_STATUS_DEFAULT


def run_audit(args, script: str, parser=None) -> int:
    """疑点复核入口的执行体。"""
    if not getattr(args, "book", None):
        message = "--book 需要书目录，例如 --book output/某书"
        if parser is not None:
            parser.error(message)
        raise SystemExit(message)

    command = args.command or "stats"
    _apply_defaults(args, command)

    # --json 时人读输出改走 stderr，stdout 只留最后那一个 JSON。
    saved_stdout = sys.stdout
    if args.json:
        sys.stdout = sys.stderr

    book = book_of(args.book)
    anomalies_path = anomalies_file(book)
    review_dir = anomalies_path.parent / "review"

    # 联网核对模式：只读写复核目录，不碰档案。
    if command in ("web-plan", "web-report"):
        data = AtlasStore(book, needs=ALL_DOMAINS).data
        anomalies = []
        if anomalies_path.exists():
            anomalies = read_json(anomalies_path).get("anomalies") or []
        if command == "web-report":
            leads_path = Path(args.leads) if args.leads else review_dir / "web-leads.json"
            code, payload = cmd_web_report(data, leads_path, review_dir)
        else:
            code, payload = cmd_web_plan(data, anomalies, review_dir, args.limit)
    else:
        report, report_path = load_report(book, anomalies_path)
        verdict_path = report_path.parent / VERDICT_FILE
        verdicts = load_verdicts(verdict_path)
        if command == "list":
            code, payload = cmd_list(report, verdicts, args)
        elif command == "show":
            code, payload = cmd_show(report, verdicts, args)
        elif command == "mark":
            code, payload = cmd_mark(report, verdicts, args, verdict_path)
        else:
            code, payload = cmd_stats(report, verdicts)

    if args.json:
        sys.stdout = saved_stdout
        emit_json(f"audit {command}", book, code, **payload)
    return code
