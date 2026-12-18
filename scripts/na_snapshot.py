"""版本快照入口的执行体：做快照，或比较两份快照。"""

from __future__ import annotations

import json

from novel_atlas.core.book import book_of
from novel_atlas.core.store import ALL_DOMAINS, AtlasStore
from novel_atlas.versions import create_snapshot, diff_snapshots

FINGERPRINT_SHOWN = 16


def run_snapshot(args, script: str, parser=None) -> int:
    """``--diff`` 不读书目录；做快照时必须有书目录。"""
    if args.diff:
        result = diff_snapshots(*args.diff)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    if not args.book:
        message = "需要 --book（做快照）或 --diff A B（比快照）"
        if parser is not None:
            parser.error(message)
        raise SystemExit(message)

    book = book_of(args.book)
    data = AtlasStore(book, needs=ALL_DOMAINS).data
    snap = create_snapshot(data, book, label=args.label or "")
    print(f"快照 v{snap['version']} → {snap['path']}")
    print(f"指纹 {snap['fingerprint'][:FINGERPRINT_SHOWN]}…")
    return 0
