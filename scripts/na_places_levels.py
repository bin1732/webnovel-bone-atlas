"""地点层级入口的执行体：体检、写回、审计三条路径。

``level`` 与 ``branch`` 不是原文抽取字段，重跑合并（用批次重建地点）会把事后
手工补的标注整体丢掉。本模块把「缺了怎么办」变成一条可执行路径：

- 体检：只读，有地点拿不到层级就以非零码结束，用来卡住「先发布再说」。
- 写回：只写能确定的结果，拿不准的列进报告等人工判定。
- 审计：只读，把根节点、结构问题与简介线索摊开，不代替人做地理判断。
"""

from __future__ import annotations

import sys
from pathlib import Path

from novel_atlas.core.book import book_of, emit_json
from novel_atlas.core.store import ALL_DOMAINS, AtlasStore
from novel_atlas.places.audit import audit_places, structure_issues
from novel_atlas.places.derive import plan
from novel_atlas.places.report import (
    audit_report,
    print_audit,
    print_rows,
    print_summary,
    print_written,
    write_derive_report,
)
from novel_atlas.places.write import write_back


def _run_audit(book, data, args, quiet: bool, report: str) -> int:
    """审计子命令。结构问题算失败，简介线索只是参考。"""
    result = audit_places(data)
    saved = sys.stdout
    if args.json:
        sys.stdout = sys.stderr
    print_audit(result, quiet)
    if report:
        audit_report(result, Path(report))
        print(f"  报告 {report}")
    code = 1 if result["issues"] else 0
    if args.json:
        sys.stdout = saved
        emit_json("place_levels audit", book, code,
                  total=result["total"], roots=len(result["roots"]),
                  issues=len(result["issues"]), hints=len(result["hints"]),
                  neighbors=len(result["neighbors"]),
                  root_items=result["roots"], issue_items=result["issues"],
                  hint_items=result["hints"], neighbor_items=result["neighbors"])
    return code


def run_place_levels(args, script: str, parser=None) -> int:
    """地点层级入口的执行体。"""
    if not getattr(args, "book", None):
        message = "--book 需要书目录，例如 --book output/某书"
        if parser is not None:
            parser.error(message)
        raise SystemExit(message)

    mode = args.command or "check"
    report = getattr(args, "report", "") or ""
    quiet = bool(getattr(args, "quiet", False))
    want_write = mode == "write"
    want_check = mode == "check"

    book = book_of(args.book)
    manifest = book / "atlas" / "manifest.json"
    data = AtlasStore(book, needs=ALL_DOMAINS).data
    places = data.get("places") or []
    entities = data.get("entities") or []

    if mode == "audit":
        return _run_audit(book, data, args, quiet, report)

    planned = plan(places, entities)
    todo, rows, unknown = planned["todo"], planned["rows"], planned["unknown"]
    filled = planned["filled"]
    broken, root_suspects = structure_issues(places)

    saved = sys.stdout
    if args.json:
        sys.stdout = sys.stderr

    print_rows(rows, quiet)
    print_summary(todo, filled, unknown, broken, root_suspects, len(places))

    if want_write:
        if filled:
            target, count = write_back(book, data, filled)
            print_written(target, count)
        elif not todo:
            print("  无需改动")

    if report:
        write_derive_report(Path(report), manifest, todo, filled, unknown,
                            broken, root_suspects, rows)

    blocking = bool(broken or root_suspects or (want_check and unknown))

    if args.json:
        sys.stdout = saved
        emit_json(f"place_levels {mode}", book, 1 if blocking else 0,
                  total=len(places), pending=len(todo),
                  derivable=len(filled), manual=len(unknown),
                  invalid_parent=len(broken), l1_structures=len(root_suspects),
                  written=str(manifest) if (want_write and filled) else None,
                  report_file=report or None,
                  items=[{"id": place.get("id"), "name": place.get("name"),
                          "parent": place.get("parent"), "level": got.get("level"),
                          "branch": got.get("branch"), "why": why, "ok": ok}
                         for place, got, why, ok in rows])
        return 1 if blocking else 0

    return 1 if blocking else 0
