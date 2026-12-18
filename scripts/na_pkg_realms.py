"""境界层：规则框架、扫描、合成、读写、校验与报告。"""

from __future__ import annotations

import json
from pathlib import Path

from novel_atlas.core.book import book_of, emit_json
from novel_atlas.merge.realms import read_pending
from novel_atlas.realms.frames import (
    BACKUP_FILE,
    OVERRIDES_FILE,
    OVERRIDES_SCHEMA,
    REALMS_FILE,
    SCAN_FILE,
    SCHEMA_VERSION,
)
from novel_atlas.realms.io import read_overrides, read_scan, write_synthesized
from novel_atlas.realms.report import report, review
from novel_atlas.realms.scan import build_families, build_scan, load_chapters, next_default_name
from novel_atlas.realms.synth import realm_id, synthesize

__all__ = [
    "BACKUP_FILE", "OVERRIDES_FILE", "OVERRIDES_SCHEMA", "REALMS_FILE", "SCAN_FILE",
    "SCHEMA_VERSION", "build_families", "build_scan", "load_chapters", "next_default_name",
    "read_overrides", "read_scan", "realm_id", "report", "review", "synthesize",
    "write_synthesized", "run_realms",
]


def run_realms(args, script: str, parser=None) -> int:
    """境界入口的执行体。"""
    if not getattr(args, "book", None):
        message = "--book 需要书目录，例如 --book output/某书"
        if parser is not None:
            parser.error(message)
        raise SystemExit(message)
    mode = args.command or "scan"
    book = book_of(args.book)

    if mode == "check":
        from novel_atlas.realms.check import check
        spec = Path(args.spec or REALMS_FILE)
        if not spec.is_absolute() and not spec.is_file():
            spec = book / spec
        return check(book, spec, as_json=args.json)

    if mode == "review":
        review(book)
        return 0

    if mode == "synthesize":
        out, path = write_synthesized(book, read_scan(book), read_overrides(book),
                                      read_pending(book))
        if args.json:
            emit_json("realms synthesize", book, 0, realms=len(out["realms"]),
                      families=len(out["families"]), file=str(path) if path else None)
            return 0
        if path:
            print(f"权威文件  {path}（{len(out['families'])} 个可比域 · "
                  f"{len(out['realms'])} 级）")
        else:
            print("权威文件  未生成（没有任何境界条目）")
        return 0

    chapters = load_chapters(book)
    scan = build_scan(chapters)
    scan["meta"] = {"comment": "", "book": str(book),
                    "chapters_analyzed": len(chapters), "notes": [], "evidence": []}

    if mode == "write":
        scan_path = Path(book) / SCAN_FILE
        scan_path.write_text(json.dumps(scan, ensure_ascii=False, indent=2) + "\n",
                             encoding="utf-8")
        out, spec_path = write_synthesized(book, scan, read_overrides(book),
                                           read_pending(book))
        if args.json:
            emit_json("realms write", book, 0, chapters=len(chapters),
                      families=len(scan["families"]), realms=len(scan["realms"]),
                      excluded=len(scan["excluded"]), scan_file=str(scan_path),
                      realms_file=str(spec_path) if spec_path else None,
                      realms_state="written" if spec_path else "empty",
                      warnings=scan.get("warnings") or [])
            return 0
        report(scan)
        print(f"\n扫描层  {scan_path}")
        if spec_path:
            print(f"权威文件  {spec_path}（{len(out['families'])} 个可比域 · "
                  f"{len(out['realms'])} 级）")
            unverified = sum(1 for realm in out["realms"] if not realm.get("verified"))
            if unverified:
                print(f"  其中 {unverified} 条未核实：realms.py --book \"{book}\" review")
        else:
            print("权威文件  未生成（本次没有识别出境界）")
        return 0

    if args.json:
        emit_json("realms scan", book, 0, chapters=len(chapters),
                  families=scan["families"], realms=scan["realms"],
                  excluded=scan["excluded"], warnings=scan["warnings"])
        return 0
    report(scan)
    return 0
