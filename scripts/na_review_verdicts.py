"""疑点复核：结论文件、终端清单与标记写入。

不重新分析小说；只读疑点索引，结论写到 ``anomalies-verdicts.json``。
"""

from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from novel_atlas.core.book import read_json

VERDICT_FILE = "anomalies-verdicts.json"
QUOTE_PREVIEW = 50


def load_report(book: Path, anomalies_path: Path | None) -> tuple[dict, Path]:
    """读疑点索引；缺文件时给出下一步该跑什么。"""
    target = anomalies_path or (Path(book) / "anomalies.json")
    if not target.exists():
        raise SystemExit(f"找不到疑点文件：{target}\n"
                         f"先运行 scripts/anomalies.py --book {book}\n"
                         f"（anomalies.py 与本脚本同目录）")
    return read_json(target), target


def load_verdicts(path: Path) -> dict:
    return read_json(path, {"version": "1.0", "updated_at": None, "verdicts": {}})


def save_verdicts(path: Path, state: dict) -> None:
    state["updated_at"] = datetime.now(timezone.utc).isoformat()
    path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def evidence_text(item: dict) -> str:
    """一条疑点的证据摘要：坐标加引文前若干字。"""
    evidence = item.get("evidence") or []
    return "；".join(f"{row.get('coordinate', '?')} {row.get('quote', '')[:QUOTE_PREVIEW]}"
                    for row in evidence) or "无证据"


def cmd_stats(report: dict, verdicts: dict) -> tuple[int, dict]:
    """按严重度、置信度、规则与复核状态汇总。"""
    items = report.get("anomalies") or []
    severity = Counter(item.get("severity") for item in items)
    confidence = Counter(item.get("confidence") for item in items)
    verdict_counts = Counter(row.get("status")
                             for row in verdicts.get("verdicts", {}).values())
    by_kind = {kind: count for kind, count in
               sorted((report.get("counts") or {}).items(),
                      key=lambda pair: (-pair[1], pair[0]))}
    print(f"标题      {report.get('source_title')}")
    print(f"覆盖      {report.get('coverage')}")
    print(f"当前章    {report.get('live_ch')}  阈值 {report.get('threshold')}")
    print(f"疑点      {len(items)} 条")
    print(f"严重度    high={severity.get('high', 0)} warning={severity.get('warning', 0)} "
          f"info={severity.get('info', 0)}")
    print(f"置信度    high={confidence.get('high', 0)} medium={confidence.get('medium', 0)} "
          f"low={confidence.get('low', 0)}")
    print(f"复核      verified={verdict_counts.get('verified', 0)} "
          f"rejected={verdict_counts.get('rejected', 0)}")
    print("规则")
    for kind, count in by_kind.items():
        print(f"  {kind:24s} {count}")
    payload = {
        "title": report.get("source_title"),
        "coverage": report.get("coverage"),
        "live_ch": report.get("live_ch"),
        "threshold": report.get("threshold"),
        "total": len(items),
        "by_severity": {key: severity.get(key, 0) for key in ("high", "warning", "info")},
        "by_confidence": {key: confidence.get(key, 0) for key in ("high", "medium", "low")},
        "by_kind": by_kind,
        "verdicts": {key: verdict_counts.get(key, 0)
                     for key in ("verified", "rejected", "pending")},
        "unmarked": len(items) - sum(verdict_counts.values()),
    }
    return 0, payload


def cmd_list(report: dict, verdicts: dict, args) -> tuple[int, dict]:
    """逐条列出疑点，可按规则、严重度、置信度筛选。"""
    items = report.get("anomalies") or []
    if args.kind:
        items = [item for item in items if item.get("kind") == args.kind]
    if args.severity:
        items = [item for item in items if item.get("severity") == args.severity]
    if args.confidence:
        items = [item for item in items if item.get("confidence") == args.confidence]
    if args.limit:
        items = items[: args.limit]
    rows = []
    for item in items:
        verdict = (verdicts.get("verdicts") or {}).get(item.get("id"), {})
        state = verdict.get("status") or "-"
        print(f"[{item.get('severity'):7s}/{item.get('confidence'):6s}/{state:9s}] "
              f"{item.get('kind'):24s} {item.get('title')}")
        print(f"  id={item.get('id')} range={item.get('chapter_range')} "
              f"{evidence_text(item)}")
        rows.append({
            "id": item.get("id"),
            "kind": item.get("kind"),
            "severity": item.get("severity"),
            "confidence": item.get("confidence"),
            "title": item.get("title"),
            "chapter_range": item.get("chapter_range"),
            "verdict": state,
            "evidence": item.get("evidence") or [],
        })
    print(f"\n{len(items)} 条")
    payload = {
        "total": len(rows),
        "filters": {"kind": args.kind, "severity": args.severity,
                    "confidence": args.confidence, "limit": args.limit},
        "items": rows,
    }
    return 0, payload


def cmd_show(report: dict, verdicts: dict, args) -> tuple[int, dict]:
    """打印单条疑点的完整内容与复核记录。"""
    for item in report.get("anomalies") or []:
        if item.get("id") == args.id:
            print(json.dumps(item, ensure_ascii=False, indent=2))
            verdict = (verdicts.get("verdicts") or {}).get(args.id)
            if verdict:
                print("\n人工复核：")
                print(json.dumps(verdict, ensure_ascii=False, indent=2))
            return 0, {"anomaly": item, "verdict": verdict or {}}
    raise SystemExit(f"找不到疑点：{args.id}")


def cmd_mark(report: dict, verdicts: dict, args, verdict_path: Path) -> tuple[int, dict]:
    """写入复核结论。结论只落在复核目录，不改档案。"""
    if not any(item.get("id") == args.id for item in report.get("anomalies") or []):
        raise SystemExit(f"找不到疑点：{args.id}")
    verdicts.setdefault("verdicts", {})[args.id] = {
        "status": args.status,
        "note": args.note or "",
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    save_verdicts(verdict_path, verdicts)
    print(f"已标记 {args.id} → {args.status}（{verdict_path}）")
    payload = {
        "id": args.id,
        # 不能叫 status：会和外壳的 status（ok / needs_attention）撞名。
        "verdict": args.status,
        "note": args.note or "",
        "verdicts_file": str(verdict_path),
        "marked_total": len(verdicts.get("verdicts") or {}),
    }
    return 0, payload
