"""按段号预览章节正文，供人工核对 ``chN:pM`` 坐标。

段落口径与检索、校验一致：段 = 非空行，空行不计；章文件在切章时已剥掉
标题行，所以 ``p1`` 是正文的第一段。本模块不读档案，只读分章结果。
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from novel_atlas.core.book import book_of, chunk_meta
from novel_atlas.seek import chapter_list, paragraphs

DEFAULT_CH = "1-10"
DEFAULT_CHARS = 80

SPAN_RE = re.compile(r"(\d+)\s*-\s*(\d+)")


def pick_chapters(spec: str, available: list[tuple[int, Path]]) -> list[tuple[int, Path]]:
    """把 ``1-10`` / ``7`` / ``1,3,5-8`` 解析成 ``[(章号, 文件)]``。

    去重后按章号排序：同一章被范围和单号同时点到时只出现一次。
    """
    picked: list[tuple[int, Path]] = []
    seen: set[int] = set()
    for raw in (spec or "").split(","):
        part = raw.strip()
        if not part:
            continue
        span = SPAN_RE.fullmatch(part)
        if span:
            low, high = int(span.group(1)), int(span.group(2))
            if low > high:
                low, high = high, low
            wanted = range(low, high + 1)
        elif part.isdigit():
            wanted = range(int(part), int(part) + 1)
        else:
            raise SystemExit(f"--ch 格式应为 1-10、7 或 1,3,5-8，收到：{part}")
        for number, path in available:
            if number in wanted and number not in seen:
                seen.add(number)
                picked.append((number, path))
    return sorted(picked)


def _chapter_titles(book) -> dict[int, str]:
    """分章元信息里的章节标题；读不到就留空，调用方回落到文件名。"""
    titles: dict[int, str] = {}
    meta_path = chunk_meta(book)
    if not meta_path:
        return titles
    try:
        meta = json.loads(Path(meta_path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return titles
    for item in meta.get("chapters") or []:
        if str(item.get("ch", "")).isdigit():
            titles[int(item["ch"])] = item.get("title") or ""
    return titles


def run_preview(args, script: str) -> int:
    """预览入口的执行体。"""
    book = book_of(args.book)
    spec = DEFAULT_CH if args.ch is None else args.ch
    width = DEFAULT_CHARS if args.chars is None else args.chars

    chapters = pick_chapters(spec, chapter_list(book))
    if not chapters:
        raise SystemExit(f"在 {book / 'chapters'} 下没有找到匹配 --ch {spec} 的章节")

    titles = _chapter_titles(book)
    for number, path in chapters:
        blocks = paragraphs(path)
        title = titles.get(number) or path.stem
        print(f"ch{number} {title}（{len(blocks)} 段）")
        for index, text in blocks:
            if width and len(text) > width:
                text = text[:width] + "…"
            print(f"  p{index}  {text}")
        print()
    return 0
