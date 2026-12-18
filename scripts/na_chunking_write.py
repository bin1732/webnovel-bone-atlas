"""切分结果的写入与输出：章节文件、前言、分章元信息与终端报告。"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from novel_atlas.core.book import emit_json, write_meta
from novel_atlas.chunking.rules import split_by_length

CHAPTER_DIR = "chapters"
CHAPTER_PATTERN = "ch-*.txt"
CHAPTER_FILE_FORMAT = "ch-{number:04d}.txt"
FRONT_MATTER_FILE = "front-matter.txt"
CHUNK_META_FILE = "chunk-meta.json"

_BLANK_RUN = re.compile(r"\n{3,}")
_WHITESPACE = re.compile(r"\s")


def build_chunks(hits, lines):
    """命中行 → 章节块。返回 ``(章节块, 重编号记录)``。

    输出编号用**顺序号**：按行位置从 1 连续编号。
    原文章号保存到 ``source_ch``，供追溯「这章原文写的是第几章」。
    """
    renumbered = []
    if not hits:
        return split_by_length(lines), renumbered

    chunks = []
    for index, hit in enumerate(hits):
        source_ch = hit["num"]
        number = index + 1
        if source_ch != number:
            renumbered.append({"ch": number, "source_ch": source_ch, "title": hit["title"]})
        hit["source_ch"] = source_ch
        hit["num"] = number
        chunks.append(hit)

    for index, hit in enumerate(chunks):
        hit["start"] = hit["line"] + 1
        hit["end"] = chunks[index + 1]["line"] if index + 1 < len(chunks) else len(lines)
        hit["_body"] = "\n".join(lines[hit["start"]:hit["end"]]).strip()
    return chunks, renumbered


def write_chapters(book: Path, chunks, front: str, min_chars: int):
    """写出章节文件与前言。

    返回 ``(章节记录, 总字数, 跳过数, 被跳过的章, 章节目录)``。
    """
    chapter_dir = Path(book) / CHAPTER_DIR
    chapter_dir.mkdir(parents=True, exist_ok=True)
    for stale in chapter_dir.glob(CHAPTER_PATTERN):
        stale.unlink()

    records = []
    total = 0
    skipped = 0
    dropped = []
    for chunk in chunks:
        body = _BLANK_RUN.sub("\n\n", chunk.get("_body", "")).strip()
        chars = len(_WHITESPACE.sub("", body))
        if chars < min_chars:
            skipped += 1
            dropped.append({"ch": chunk["num"], "title": chunk["title"], "words": chars})
            continue
        file_name = CHAPTER_FILE_FORMAT.format(number=chunk["num"])
        (chapter_dir / file_name).write_text(body, encoding="utf-8")
        records.append({
            "ch": chunk["num"],
            "vol": chunk.get("vol"),
            "vol_name": chunk.get("volname"),
            "title": chunk["title"],
            "file": file_name,
            "words": chars,
            "source_ch": chunk.get("source_ch"),
        })
        total += chars

    if front:
        (Path(book) / FRONT_MATTER_FILE).write_text(front, encoding="utf-8")
    return records, total, skipped, dropped, chapter_dir


def build_meta(context: dict) -> dict:
    records = context["records"]
    return {
        "source": Path(context["src"]).name,
        "encoding": context["enc"],
        "detected_mode": context["name"],
        "detected_desc": context["desc"],
        "used_fallback": context["used_fallback"],
        "candidates": context["diag"],
        "chapters_found": context["total_found"],
        "chapters_written": len(records),
        "chapters_skipped": context["skipped"],
        "skipped_chapters": context["dropped"],
        "absorbed_specials": context["absorbed"],
        "renumbered_chapters": context["renumbered"],
        "total_chars": context["total"],
        "volume_count": len({record["vol"] for record in records if record["vol"]}),
        "has_front_matter": bool(context["front"]),
        "chapters": records,
    }


def emit_result(book: Path, meta: dict) -> int:
    """``--json``：按稳定字段名输出同一份事实。

    返回退出码：一章都没写出是整体失败（1），部分短章被跳过仍是成功（0）。
    """
    records = meta["chapters"]
    warnings = []
    if not records:
        warnings = [
            f"没有写出任何章节：切出 {meta['_chunks']} 块，全部短于 --min-chars {meta['_min']}",
            "短篇/样书加 --min-chars 0 重跑；否则先确认章节标题被识别（可用 --mode 强制模式）",
        ]
    elif meta["chapters_skipped"]:
        warnings = [
            f"{meta['chapters_skipped']} 章短于 --min-chars {meta['_min']}，未写入 chapters/、"
            f"也不会进入抽取（章号见 skipped_chapters）；原文确有短章就加 --min-chars 0 重跑"
        ]
    code = 0 if records else 1
    emit_json("chunk", book, code,
              status="needs_attention" if not records else None,
              source=meta["source"], encoding=meta["encoding"],
              mode=meta["detected_mode"], mode_desc=meta["detected_desc"],
              used_fallback=meta["used_fallback"],
              chapters_found=meta["chapters_found"], chapters_written=len(records),
              chapters_skipped=meta["chapters_skipped"],
              skipped_chapters=meta["skipped_chapters"],
              absorbed_specials=meta["absorbed_specials"] or None,
              total_chars=meta["total_chars"], volume_count=meta["volume_count"],
              has_front_matter=meta["has_front_matter"],
              renumbered_chapters=meta["renumbered_chapters"] or None,
              chapters=records, warnings=warnings or None)
    return code


def print_report(context: dict, meta: dict, chapter_dir: Path) -> None:
    records = context["records"]
    total = context["total"]
    dropped = context["dropped"]
    skipped = context["skipped"]
    min_chars = context["min_chars"]
    front = context["front"]
    name, desc = context["name"], context["desc"]

    if context["quiet"]:
        print(f"{name}\t{len(records)}\t{total}")
        if not records:
            print(f"⚠ 没有写出任何章节：{len(context['chunks'])} 块全部短于 --min-chars {min_chars}，"
                  "短篇/样书加 --min-chars 0 重跑", file=sys.stderr)
        elif dropped:
            print(f"⚠ {skipped} 章短于 --min-chars {min_chars} 未写入，"
                  f"章号见 chunk-meta.json 的 skipped_chapters", file=sys.stderr)
        return

    print(f"编码        {context['enc']}")
    print(f"采用模式    {name}（{desc}）" + ("  ⚠ 兜底切分" if context["used_fallback"] else ""))
    if not context["forced"]:
        print("候选诊断")
        shown = sorted(context["diag"], key=lambda item: str(item.get("score")), reverse=True)[:4]
        for entry in shown:
            mark = " ←" if entry["mode"] == name else ""
            print(f"  {entry['mode']:<14} 命中 {entry['hits']:>5}  "
                  f"递增率 {entry.get('inc_rate', '-'):<6}  得分 {entry.get('score', '-')}{mark}")
    print(f"写出章节    {len(records)}（跳过 {skipped} 个过短章）")
    if context["absorbed"]:
        names = "、".join(context["absorbed"][:6]) + ("…" if len(context["absorbed"]) > 6 else "")
        print(f"特殊标题    {names}（{len(context['absorbed'])} 个没占到空章号，"
              "正文已并入相邻章节/前言，未挤掉任何真章）")
    print(f"总字数      {total:,}")
    if records:
        sizes = [record["words"] for record in records]
        print(f"章字数      {min(sizes)} ~ {max(sizes)}，平均 {total // len(records)}")
        print(f"首章        {records[0]['vol_name'] or ''} {records[0]['title']}".strip())
        print(f"末章        {records[-1]['vol_name'] or ''} {records[-1]['title']}".strip())
    if front:
        print(f"前言        front-matter.txt（{len(_WHITESPACE.sub('', front))} 字）")
    print(f"输出        {chapter_dir}")

    if dropped and records:
        print()
        print(f"⚠ {skipped} 章不足 --min-chars {min_chars} 字，未写入 chapters/：")
        for item in dropped[:8]:
            print(f"    ch{item['ch']:<4} {item['words']:>4} 字  {item['title'][:32]}")
        if len(dropped) > 8:
            print(f"    …另有 {len(dropped) - 8} 章，完整清单见 chunk-meta.json")
        print(f"  这些章不会进入抽取，后续章节覆盖率按 {len(records)}/{context['total_found']} 算。")
        print("  原文确有短章（一段话成章、卷末短章）就加 --min-chars 0 重跑。")
    if not records and context["chunks"]:
        print()
        print(f"⚠ 没有写出任何章节：切出 {len(context['chunks'])} 块，全部短于 --min-chars {min_chars}")
        print("  短篇/样书加 --min-chars 0 重跑；否则先确认章节标题被识别（可用 --mode 强制模式）")


def save_meta(book: Path, meta: dict) -> None:
    """写分章元信息，并给书身份落一个初值（后续合并会在此基础上补齐）。"""
    (Path(book) / CHUNK_META_FILE).write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    write_meta(book, {"source_file": meta["source"]})


def run_chunk(args, script: str) -> int:
    """切章入口的执行体。"""
    from novel_atlas.chunking.readers import load_lines
    from novel_atlas.chunking.rules import identify, parse_chapter_range

    lines, encoding = load_lines(args.src)
    name, desc, hits, diagnostics, used_fallback, absorbed = identify(lines, args.mode)

    chunks, renumbered = build_chunks(hits, lines)
    # 前言：第一个章节标题之前的内容（简介、序、声明）
    front = ""
    if hits and hits[0]["line"] > 0:
        front = "\n".join(lines[:hits[0]["line"]]).strip()
    total_found = len(chunks)

    if args.range and args.limit:
        raise SystemExit("--range 与 --limit 不能同时使用")
    if args.range:
        start, end = parse_chapter_range(args.range)
        chunks = [chunk for chunk in chunks if start <= chunk["num"] <= end]
    elif args.limit:
        chunks = [chunk for chunk in chunks if chunk["num"] <= args.limit]

    book = Path(args.book).expanduser()
    if book.exists() and not book.is_dir():
        raise SystemExit(f"--book 要传书目录，不是文件：{book}\n"
                         f"  正确写法：--book {book.parent}")
    book.mkdir(parents=True, exist_ok=True)
    book = book.resolve()

    min_chars = args.min_chars if args.min_chars is not None else 300
    records, total, skipped, dropped, chapter_dir = write_chapters(book, chunks, front, min_chars)
    context = {
        "src": args.src, "enc": encoding, "name": name, "desc": desc,
        "used_fallback": used_fallback, "diag": diagnostics, "total_found": total_found,
        "records": records, "skipped": skipped, "dropped": dropped,
        "absorbed": absorbed, "renumbered": renumbered, "total": total,
        "front": front, "chunks": chunks, "quiet": args.quiet,
        "forced": bool(args.mode), "min_chars": min_chars,
    }
    meta = build_meta(context)
    meta["_chunks"], meta["_min"] = len(chunks), min_chars
    save_meta(book, {key: value for key, value in meta.items() if not key.startswith("_")})

    if args.json:
        return emit_result(book, meta)
    print_report(context, meta, chapter_dir)
    return 0 if records else 1
