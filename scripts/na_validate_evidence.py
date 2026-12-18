"""证据校验：坐标与原文片段。

规则实现在共享的证据模块里，批次校验与档案校验共用一份；这里只准备章节总数与
章节目录，并把校验器交回去——空间关系还要用它读章文本。
"""

from __future__ import annotations

from novel_atlas.core.evidence import EvidenceChecker


def check(data, report, meta, book):
    chapters_total = meta.get("chapters") if isinstance(meta.get("chapters"), int) else None
    chapters_dir = (book / "chapters") if book is not None else None
    checker = EvidenceChecker(report, chapters_total=chapters_total,
                              chapters_dir=chapters_dir)
    checker.check(data)
    return checker
