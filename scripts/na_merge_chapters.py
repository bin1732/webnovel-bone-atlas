"""章节与卷：补全分章元信息的字数与卷信息，只按已分析章节归卷。"""

from __future__ import annotations

from novel_atlas.core.refs import EntityIndex, resolve_value

HOOK_TYPES = ("悬念", "反转", "冲突", "危机", "爽点", "无")
EMOTIONS = ("爽", "压抑", "紧张", "温情", "悲", "平")
DEFAULT_HOOK_TYPE = "无"
DEFAULT_EMOTION = "平"
MAX_SUMMARY_CHARS = 80


def merge_chapters(batches, chunk_meta, index=None, foreshadow_map=None):
    """章节以分章元信息为准补字数与卷；摘要等取抽取结果。

    ``index`` 是合并后的最终引用索引（带旧标识到最终标识的重映射）：参战方
    允许写标识或正名。

    首现登记的契约是**本批**，所以先按批次建局部索引解析：实体再经最终索引落到
    最终标识，伏笔经归并映射改写。跨批写进来的登记解析不出，原样保留，由清理
    阶段剔除——这样批次校验与合并对同一字段的范围判断一致。
    """
    index = index or EntityIndex()
    foreshadow_map = foreshadow_map or {}
    meta_chapters = {}
    for record in chunk_meta.get("chapters", []):
        if isinstance(record.get("ch"), int):
            meta_chapters[record["ch"]] = record

    local, local_foreshadows = {}, {}
    by_chapter = {}
    for source, batch in batches:
        local[source] = EntityIndex.from_batches([(source, batch)])
        local_foreshadows[source] = {
            str(foreshadow["id"]) for foreshadow in (batch.get("foreshadows") or [])
            if isinstance(foreshadow, dict) and foreshadow.get("id")}
        for chapter in batch.get("chapters", []):
            number = chapter.get("ch")
            if isinstance(number, int) and number not in by_chapter:
                by_chapter[number] = (source, chapter)

    out = []
    for number in sorted(by_chapter):
        source, chapter = by_chapter[number]
        chapter = dict(chapter)
        reference = meta_chapters.get(number)
        if reference:
            chapter["words"] = reference.get("words") or chapter.get("words", 0)
            if reference.get("title"):
                # 标题是原文事实，分章元信息从源文件逐字提取；抽取端的转写会偶尔改写，
                # 一律以元信息为准
                chapter["title"] = str(reference["title"]).strip()
            if reference.get("vol"):
                chapter["volume"] = f"v{reference['vol']}"
        chapter.setdefault("words", 0)
        tension = chapter.get("tension")
        chapter["tension"] = (max(0.0, min(1.0, float(tension)))
                              if isinstance(tension, (int, float)) else 0.0)
        if chapter.get("hook_type") not in HOOK_TYPES:
            chapter["hook_type"] = DEFAULT_HOOK_TYPE
        if chapter.get("emotion") not in EMOTIONS:
            chapter["emotion"] = DEFAULT_EMOTION
        chapter["summary"] = (chapter.get("summary") or "").strip()[:MAX_SUMMARY_CHARS]

        # 早期批次把参战方写成 s/t，统一成契约里的 a/b
        for battle in (chapter.get("battles") or []):
            if battle.get("a") is None and battle.get("s") is not None:
                battle["a"] = battle["s"]
            if battle.get("b") is None and battle.get("t") is not None:
                battle["b"] = battle["t"]
            battle.pop("s", None)
            battle.pop("t", None)
            battle["a"] = (resolve_value(index, "chapters.battles.a", battle.get("a"))
                           or battle.get("a"))
            battle["b"] = (resolve_value(index, "chapters.battles.b", battle.get("b"))
                           or battle.get("b"))

        # 首现登记只认本批：留空标识的新实体在本批里能按正名查到；跨批的名字
        # 不该出现在这个字段里。解析不出的原样保留，交给清理阶段剔除
        if chapter.get("new_entities"):
            batch_index = local[source]
            resolved = []
            for item in chapter["new_entities"]:
                hit = resolve_value(batch_index, "chapters.new_entities", item)
                resolved.append((index.resolve(hit) if hit else None) or item)
            chapter["new_entities"] = resolved
        # 伏笔同理只认本批；归并后标识可能并到别处或加后缀，按映射改写
        if chapter.get("new_foreshadows"):
            here = local_foreshadows[source]
            resolved = []
            for item in chapter["new_foreshadows"]:
                key = item if isinstance(item, str) else str(item)
                resolved.append(foreshadow_map.get(key, item) if key in here else item)
            chapter["new_foreshadows"] = resolved
        out.append(chapter)
    return out


def build_volumes(chunk_meta, chapters):
    """只从**已分析章节**归卷，避免只拆了一部分时把后面的卷写成越界章号。"""
    names = {}
    for record in chunk_meta.get("chapters", []):
        volume = record.get("vol")
        if volume:
            names.setdefault(volume, record.get("vol_name") or f"第{volume}卷")

    groups = {}
    for chapter in chapters:
        volume = chapter.get("volume")
        if not volume:
            continue
        number = volume[1:] if str(volume).startswith("v") else str(volume)
        groups.setdefault(number, []).append(chapter["ch"])

    volumes = []
    for number in sorted(groups, key=lambda item: int(item) if str(item).isdigit() else 999):
        chapter_numbers = groups[number]
        label = names.get(int(number)) if str(number).isdigit() else None
        label = label or names.get(number) or f"第{number}卷"
        volumes.append({"id": f"v{number}", "name": label,
                        "ch_start": min(chapter_numbers), "ch_end": max(chapter_numbers),
                        "summary": ""})

    if not volumes:                      # 章节没标卷时退回分章元信息，但仍以已分析章号为界
        live = max((chapter["ch"] for chapter in chapters), default=0)
        for record in chunk_meta.get("chapters", []):
            volume = record.get("vol")
            if not volume or record["ch"] > live:
                continue
            if volumes and volumes[-1]["id"] == f"v{volume}":
                volumes[-1]["ch_end"] = max(volumes[-1]["ch_end"], record["ch"])
            elif all(item["id"] != f"v{volume}" for item in volumes):
                volumes.append({"id": f"v{volume}",
                                "name": record.get("vol_name") or f"第{volume}卷",
                                "ch_start": record["ch"], "ch_end": record["ch"],
                                "summary": ""})
    return volumes
