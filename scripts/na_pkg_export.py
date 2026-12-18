"""导出域：档案到作者与读者可直接使用的格式，以及导出入口的执行体。

五种产物：伏笔清单（改稿对照）、角色表、Markdown 设定集、单文件设定集、多页静态站。
档案比批次旧时默认拒绝导出：导出物会与批次不一致，半成品不该被当成成品发出去。
"""

from __future__ import annotations

from novel_atlas.core.book import book_of, out_path
from novel_atlas.core.store import atlas_stale_reason
from novel_atlas.export.common import load
from novel_atlas.export.csv import export_csv, export_fs
from novel_atlas.export.html import export_single
from novel_atlas.export.markdown import export_md
from novel_atlas.export.site import export_site

__all__ = ["export_csv", "export_fs", "export_md", "export_single", "export_site",
           "load", "run_export"]

EXPORTERS = {
    "fs": export_fs,
    "md": export_md,
    "csv": export_csv,
    "single": export_single,
    "site": export_site,
}


def run_export(args, script: str) -> int:
    """导出入口的执行体。"""
    book = book_of(args.book)
    if not args.allow_stale:
        stale = atlas_stale_reason(book)
        if stale:
            raise SystemExit(f"{stale}\n  （确实要导出半成品加 --allow-stale）")

    data = load(book)
    out_dir = out_path(book, args.out, "export")
    out_dir.mkdir(parents=True, exist_ok=True)

    formats = list(EXPORTERS) if args.format == "all" else [args.format]
    made = [EXPORTERS[name](data, out_dir) for name in formats]

    for path in made:
        if path.is_dir():
            pages = sum(1 for _ in path.rglob("*.html"))
            print(f"{path}/（{pages} 个页面）")
        else:
            print(f"{path}（{path.stat().st_size / 1024:.1f} KB）")
    return 0
