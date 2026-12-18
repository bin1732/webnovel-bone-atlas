"""原文定位：按关键词回坐标与上下文段落。

坐标口径与全产品一致：``chN:pM`` 指第 N 章第 M 个非空段落，空行不计。
章文件在切章时已经剥掉标题行，因此 ``p1`` 永远是正文的第一段。

本模块只做定位，不读档案；返回的段落文本已经截断过长度，
避免把整章塞进上下文。
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from novel_atlas.core.book import book_of, chapter_files

# 章号范围只认「起-止」，后面带什么尾巴都容忍：手写参数时多写一个单位很常见。
RANGE_RE = re.compile(r"(\d+)\s*-\s*(\d+)")

DEFAULT_CONTEXT = 2
DEFAULT_LIMIT = 20
CONTEXT_WIDTH = 100


def chapter_list(book) -> list[tuple[int, Path]]:
    """书目录下的 ``(章号, 文件)``，按章号升序。"""
    return chapter_files(Path(book) / "chapters")


def paragraphs(path) -> list[tuple[int, str]]:
    """章内的非空段落 → ``[(段号, 文本)]``。

    段号是「第几个非空行」。证据坐标与校验的越界判定都按这个口径，
    所以这里不能给物理行号：段间有空行的章会对不上段。
    """
    lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    return list(enumerate((line.strip() for line in lines if line.strip()), 1))


def _chapter_window(spec: str) -> tuple[int, int]:
    """把 ``--chapter-range`` 解析成闭区间；不写就是全书。"""
    if not spec:
        return 1, 10 ** 9
    match = RANGE_RE.match(spec)
    if not match:
        raise SystemExit("--chapter-range 格式应为 50-100")
    return int(match.group(1)), int(match.group(2))


def _collect_hits(book, keyword: str, context: int, limit: int,
                  window: tuple[int, int], ignore_case: bool) -> list[dict]:
    """按章序、段序收集命中，满 ``limit`` 处即停。"""
    low, high = window
    needle = keyword.lower() if ignore_case else keyword
    hits: list[dict] = []
    for number, path in chapter_list(book):
        if not low <= number <= high:
            continue
        blocks = paragraphs(path)
        for position, (index, text) in enumerate(blocks):
            haystack = text.lower() if ignore_case else text
            if needle not in haystack:
                continue
            before = blocks[max(0, position - context):position]
            after = blocks[position + 1:position + 1 + context]
            hits.append({
                "coordinate": f"ch{number}:p{index}",
                "ch": number,
                "p": index,
                "text": text,
                "before": [item for _, item in before],
                "after": [item for _, item in after],
            })
            if len(hits) >= limit:
                break
        if len(hits) >= limit:
            break
    return hits


def _print_text(keyword: str, hits: list[dict], limit: int) -> None:
    """人读形态：命中段标 ▸，上下文段标 … 并截断。"""
    capped = "（已截断，用 --limit 调整）" if len(hits) >= limit else ""
    print(f"「{keyword}」命中 {len(hits)} 处{capped}")
    for hit in hits:
        print(f"\n— {hit['coordinate']} —")
        for line in hit["before"]:
            print(f"  … {line[:CONTEXT_WIDTH]}")
        print(f"  ▸ {hit['text']}")
        for line in hit["after"]:
            print(f"  … {line[:CONTEXT_WIDTH]}")


def run_seek(args, script: str) -> int:
    """检索入口的执行体。"""
    book = book_of(args.book)
    context = DEFAULT_CONTEXT if args.context is None else args.context
    limit = DEFAULT_LIMIT if args.limit is None else args.limit
    window = _chapter_window(args.chapter_range or "")

    hits = _collect_hits(book, args.keyword, context, limit, window, args.ignore_case)

    if args.json:
        print(json.dumps(hits, ensure_ascii=False, indent=2))
    else:
        _print_text(args.keyword, hits, limit)
    return 0 if hits else 1
