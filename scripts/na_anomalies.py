"""疑点索引入口的执行体：读档案、跑规则、写 ``anomalies.json``。"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from novel_atlas.anomaly_rules import anomaly_known, build_anomalies
from novel_atlas.core.book import book_of
from novel_atlas.core.store import ALL_DOMAINS, AtlasStore

LIST_LIMIT = 80


def run_anomalies(args, script: str) -> int:
    """生成疑点索引。``--cutoff`` 同时充当当前章，并滤掉证据晚于它的疑点。"""
    book = book_of(args.book)
    data = AtlasStore(book, needs=ALL_DOMAINS).data

    live = args.cutoff or args.live
    report = build_anomalies(data, live=live)
    if args.cutoff:
        report["anomalies"] = [item for item in report["anomalies"]
                               if anomaly_known(item, args.cutoff)]
        report["total"] = len(report["anomalies"])
        report["counts"] = dict(Counter(item.get("kind")
                                         for item in report["anomalies"]))
        report["cutoff_ch"] = args.cutoff

    out_dir = Path(args.out) if args.out else book
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / "anomalies.json"
    # 产物统一换行符，避免在 Windows 上重建后出现整份文件的假变更。
    with open(target, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(report, ensure_ascii=False, indent=2))

    print(f"疑点 {report['total']} 条 → {target}")
    for kind, count in sorted(report["counts"].items(), key=lambda pair: -pair[1]):
        print(f"  {kind:24s} {count}")
    if args.list:
        for item in report["anomalies"][:LIST_LIMIT]:
            print(f"- [{item['severity']}/{item['confidence']}] {item['title']}")
    return 0
