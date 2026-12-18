"""合并管线：把书目录的输入组装成档案切片。

输入不只有批次：抽取批次（实体、关系、章节、伏笔、地点、设定、境界）、
分章元信息（章号、字数、卷目）、境界体系文件、空间数据、提及轨迹、
书名页与书身份文件、章节目录（合并前复查）与源文件（全文字数）。
任一变化都会改变输出。档案目录是这些输入的派生物，每次整体重写，不读旧内容。

这里只负责编排；各域规则放在同目录的独立模块。
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path

from novel_atlas.core.batches import load_batches
from novel_atlas.core.book import read_meta
from novel_atlas.core.refs import EntityIndex
from novel_atlas.lint import check as lint_check, check_cross_batch as cross_check
from novel_atlas.merge.chapters import build_volumes, merge_chapters
from novel_atlas.merge.cleanup import (
    drop_dangling_relations,
    drop_unknown_chapter_refs,
    repair_entity_parents,
)
from novel_atlas.merge.concepts import merge_concepts, prune_concept_duplicates
from novel_atlas.merge.entities import merge_entities, normalize_groups
from novel_atlas.merge.foreshadows import apply_status, attach_mentions, merge_foreshadows
from novel_atlas.merge.places import (
    apply_place_overrides,
    merge_places,
    read_place_overrides,
)
from novel_atlas.merge.realms import (
    PENDING_FILE,
    apply_pending,
    apply_power_history,
    collect_pending,
    load_realms,
    merge_pending,
    order_power_history,
    pending_status,
    read_pending,
    view_index,
    write_pending,
)
from novel_atlas.merge.relations import merge_relations
from novel_atlas.merge.spatial import load_spatial
from novel_atlas.sources import (
    count_chars,
    find_source_file,
    parse_blurb,
    parse_front_matter,
    parse_source_name,
)

DATA_SCHEMA_VERSION = "2.0"
DEFAULT_GENRE = "未标注"
DEFAULT_STATUS = "完结"
UNKNOWN_AUTHOR = "未知"
MAX_BLURB_CHARS = 160
MAX_SHOWN = 5
MAX_SHOWN_CROSS = 10
PROGRESS_BATCH_SIZE = 10
STAMP_PENDING = "pending"


def content_stamp(data):
    """按最终数据算稳定指纹（摘要前 16 位），替代每次合并都变的时间戳。"""
    raw = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _chapter_range(batch):
    numbers = [chapter.get("ch") for chapter in (batch.get("chapters") or [])
               if isinstance(chapter.get("ch"), int)]
    return [min(numbers), max(numbers)] if numbers else None


def _write_progress(root, batch_dir, batches, chunk_meta, stamp=""):
    """记录每批状态，供判断续跑点，不再靠列目录。"""
    now = stamp or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    done = {name: _chapter_range(batch) for name, batch in batches}
    rows = []
    for item in sorted(batch_dir.glob("batch-*.json")):
        status = ("failed" if item.name.endswith(".failed.json")
                  else ("done" if item.name in done else "pending"))
        span = done.get(item.name)
        if span is None and status == "pending":
            try:
                span = _chapter_range(json.loads(item.read_text(encoding="utf-8")))
            except (OSError, json.JSONDecodeError):
                span = None
        rows.append({"batch": item.stem, "ch_range": span, "status": status,
                     "at": now if status == "done" else None})
    # 分章元信息里有全部章号时，把尚未写出的批次也列为待办
    all_chapters = [chapter.get("ch") for chapter in (chunk_meta.get("chapters") or [])
                    if isinstance(chapter.get("ch"), int)]
    covered = set()
    for row in rows:
        if row["ch_range"]:
            covered.update(range(row["ch_range"][0], row["ch_range"][1] + 1))
    for start in range(0, len(all_chapters), PROGRESS_BATCH_SIZE):
        block = all_chapters[start:start + PROGRESS_BATCH_SIZE]
        if any(number in covered for number in block):
            continue
        index = start // PROGRESS_BATCH_SIZE + 1
        rows.append({"batch": f"batch-{index:02d}",
                     "ch_range": [block[0], block[-1]], "status": "pending", "at": None})
    rows.sort(key=lambda row: row["batch"])
    (Path(root) / "progress.json").write_text(
        json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")


def merge_book(root, *, out="", batches="", title="", author="", genre=DEFAULT_GENRE,
               platform="", status=DEFAULT_STATUS, elapsed=0, allow_lint_errors=False):
    """读输入、写档案目录与合并记录。

    返回 ``(数据, 合并记录, 输出路径, 统计)``。
    """
    root = Path(root)
    if batches:
        given = Path(batches)
        batch_dir = given if given.is_absolute() else root / given
    else:
        batch_dir = root / "out"
    loaded = load_batches(batch_dir)
    print(f"读入 {len(loaded)} 个批次（{batch_dir}）")

    meta_path = root / "chunk-meta.json"
    chunk_meta = (json.loads(meta_path.read_text(encoding="utf-8"))
                  if meta_path.exists() else {})

    # 合并前复查每批：批次校验的错误直接拒绝合并（显式放行才继续），只报错误不拦警告。
    # 跨批检查不随显式放行放行。
    cross_errors, cross_warnings = cross_check(loaded)
    if cross_warnings:
        print(f"跨批检查：{len(cross_warnings)} 条提示")
        for warning in cross_warnings[:MAX_SHOWN]:
            print(f"  ! {warning}")
    if cross_errors:
        print(f"跨批检查未通过：{len(cross_errors)} 条错误")
        for error in cross_errors[:MAX_SHOWN_CROSS]:
            print(f"  ✗ {error}")
        print("  按提示改批次后重跑；这些错误不能用 --allow-lint-errors 跳过。")
        raise SystemExit(1)
    chapters_dir = root / "chapters"
    # 关系端点允许引用前面批次建立的实体：先汇总全部可引用标识与正名。
    # 留空标识的派生标识与唯一正名都要算进来，不能只收字面标识。
    known = EntityIndex.from_batches(loaded)
    problems = []
    for name, batch in loaded:
        errors, _ = lint_check(batch, chunk_meta,
                               chapters_dir if chapters_dir.is_dir() else None,
                               None, known=known)
        if errors:
            problems.append((name, errors))
    if problems:
        if allow_lint_errors:
            print(f"批次复查：{len(problems)} 个批次有 lint error，"
                  "按 --allow-lint-errors 继续合并")
        else:
            print(f"合并前复查：{len(problems)} 个批次有 lint error，已拒绝合并")
            for name, errors in problems:
                print(f"  {name}")
                for error in errors[:MAX_SHOWN]:
                    print(f"    - {error}")
            print("  修好批次后重跑；确需强行合并加 --allow-lint-errors")
            raise SystemExit(1)
    overrides_path = root / "merge_overrides.json"
    overrides = (json.loads(overrides_path.read_text(encoding="utf-8"))
                 if overrides_path.exists() else {})
    if overrides:
        print(f"读入归并覆盖 {overrides_path.name}")

    entities, id_map, name_map, merge_log = merge_entities(
        loaded, overrides, generated_at=STAMP_PENDING, with_names=True)
    entities = normalize_groups(entities)
    # 合并阶段的引用索引：旧标识 → 最终标识，正名 → 最终标识（歧义不猜）
    index = EntityIndex.from_name_map(id_map, name_map)
    relations = merge_relations(loaded, index)
    # 伏笔先合并：章节的首现登记要用它的「旧标识 → 最终标识」映射
    foreshadows, foreshadow_map = merge_foreshadows(
        loaded, taken_ids={entity["id"] for entity in entities}, with_map=True)
    chapters = merge_chapters(loaded, chunk_meta, index, foreshadow_map)
    places = merge_places(
        loaded,
        taken_ids={entity["id"] for entity in entities}
        | {item["id"] for item in foreshadows},
        entity_names={entity["id"]: entity["name"] for entity in entities},
    )
    # 地点层级审计的人工结论优先级最高
    place_overrides = read_place_overrides(root)
    overridden = apply_place_overrides(places, place_overrides)
    if overridden:
        print(f"  地点层级人工结论 {overridden} 条（来自 place_levels.overrides.json）")

    # 人工证据化空间数据：补充地点（标识已存在则跳过，不覆盖批次抽取结果），
    # 空间关系原样挂到顶层；无空间数据时关系为空列表，字段保持存在
    extra_places, spatial_relations, map_layout = load_spatial(root)
    place_ids = {place["id"] for place in places}
    spatial_places_added = 0
    for place in extra_places:
        place_id = place.get("id")
        if not place_id:
            print(f"  空间地点缺少 id，已跳过：{str(place)[:60]}")
            continue
        if place_id in place_ids:
            print(f"  空间地点冲突跳过：{place_id} 已存在，不覆盖已有地点")
            continue
        places.append(dict(place))
        place_ids.add(place_id)
        spatial_places_added += 1

    concepts = merge_concepts(
        loaded,
        taken_ids={entity["id"] for entity in entities}
        | {item["id"] for item in foreshadows}
        | {place["id"] for place in places},
    )
    entities, pruned = prune_concept_duplicates(entities, relations, concepts)
    if pruned:
        print(f"  清理与设定重复的器物 {pruned} 个")
    merge_log["summary"]["entity_merge_output"] = merge_log["summary"]["output_entities"]
    merge_log["summary"]["pruned_item_concepts"] = pruned
    merge_log["summary"]["output_entities"] = len(entities)

    realms, families, excluded_realms, realm_timelines = load_realms(root, loaded)
    # 体系里没有的境界名先收进清单，再按清单里的结论处理时间线。
    # 没有结论的不进档案：否则要等校验到最后才报「境界不在体系中」，那时已没法补救。
    found = collect_pending(loaded, realms, excluded_realms)
    pending = merge_pending(read_pending(root), found)
    write_pending(root, pending)
    dropped_timelines, waiting = apply_pending(entities, pending["items"], realms)
    apply_power_history(entities, id_map, realms, realm_timelines)
    order_power_history(entities, realms)
    status_of = {item["name"]: pending_status(item) for item in pending["items"]}
    if not (root / "realms.json").exists():
        print("  没有 realms.json：境界体系为空（先跑 realms.py --book <书目录> write）")
    todo = [name for name in found if status_of.get(name) == "pending"]
    # 写了结论却没生效的两种情况：确认的境界还没进体系文件；别名的目标认不出
    marked = [name for name in sorted(waiting) if status_of.get(name) == "realm"]
    broken = [(item["name"], item.get("alias_of")) for item in pending["items"]
              if pending_status(item) == "alias" and item["name"] in waiting]
    if todo:
        print(f"  待处理境界名 {len(todo)} 个（体系里没有，结论写在 {PENDING_FILE}）")
    if marked:
        print(f"  ⚠ {len(marked)} 个名字已标为境界、还没进 realms.json："
              f"先跑 realms.py --book <书目录> synthesize（{'、'.join(marked[:MAX_SHOWN])}）")
    if broken:
        print(f"  ⚠ {len(broken)} 个名字标为别名、但 alias_of 认不出："
              + "、".join(f"{name} → {target}" for name, target in broken[:MAX_SHOWN]))
    if dropped_timelines:
        merge_log["summary"]["power_history_held"] = dropped_timelines
    merge_log["summary"]["realm_names_pending"] = len(todo)

    alive = {entity["id"] for entity in entities}
    relations = drop_dangling_relations(relations, alive)
    drop_unknown_chapter_refs(chapters, alive, {item["id"] for item in foreshadows})
    repair_entity_parents(entities, alive)

    front_title, front_author = parse_front_matter(root)
    source_title, source_author = parse_source_name(chunk_meta.get("source", ""))
    # 书名页优先于源文件名：文件名常是处理后的代号，那是给脚本看的，不是给读者看的
    title = title or front_title or source_title
    author = author or front_author or source_author or UNKNOWN_AUTHOR
    source_file = chunk_meta.get("source", "")
    source_path = find_source_file(root, source_file)
    book_chars = count_chars(source_path) if source_path else None
    blurb = str(read_meta(root).get("blurb") or parse_blurb(root) or "").strip()
    blurb = re.sub(r"\s+", " ", blurb)
    if len(blurb) > MAX_BLURB_CHARS:
        blurb = blurb[:MAX_BLURB_CHARS].rstrip() + "…"

    total_chapters = chunk_meta.get("chapters_found") or len(chapters)
    data = {
        "meta": {
            "schema_version": DATA_SCHEMA_VERSION,
            "title": title,
            "author": author,
            "genre": genre,
            "platform": platform,
            "status": status,
            "source_file": source_file,
            # chars 是已分析部分；chars_full 是源文件全文（找不到源文件时与 chars 相同）
            "chars": chunk_meta.get("total_chars", 0),
            "chars_full": book_chars if book_chars else chunk_meta.get("total_chars", 0),
            "chapters": total_chapters,
            "analyzed_at": "",   # 数据组装完成后填内容指纹
            "model": "manual",
            "cost_cny": 0,
            "elapsed_sec": elapsed,
            "coverage": {"chapters_done": len(chapters),
                         "chapters_skipped": max(total_chapters - len(chapters), 0)},
            "blurb": blurb,
            "note": (f"分批抽取后合并；{len(entities)} 个实体经名称/别名归并"
                     + "；原生抽取"
                     + ("；chars 为已分析部分，chars_full 为全书" if book_chars
                        else "；未找到源文件，chars/chars_full 均为已切分章节字数")),
        },
        "volumes": build_volumes(chunk_meta, chapters),
        "realms": realms,
        "families": families,
        "excluded": excluded_realms,
        # 展示序号由合并期一次生成：下游谁都不许再自己算扁平化
        "view_index": view_index(families, realms) if realms else {},
        "entities": entities,
        "relations": relations,
        "chapters": chapters,
        "foreshadows": foreshadows,
        "knowledge": [],
        "places": places,
        "concepts": concepts,
        "spatial_relations": spatial_relations,
    }
    # 示意布局缺省时不写该键，视图回退拓扑；提供时原样挂到顶层
    if map_layout is not None:
        data["map_layout"] = map_layout

    attached = attach_mentions(root, foreshadows)
    if attached:
        print(f"  提及轨迹 {attached} 条（来自 mentions.json）")

    threshold_chapters, status_changed = apply_status(data)

    # 指纹在所有数据组装完成后算一次，三处输出共用：同输入重复合并字节一致
    stamp = content_stamp(data)
    data["meta"]["analyzed_at"] = stamp
    merge_log["generated_at"] = stamp

    out_path = Path(out) if out else root / "data.json"
    merge_log["summary"]["chapters_done"] = len(chapters)
    merge_log["summary"]["relations_out"] = len(relations)
    merge_log["summary"]["foreshadows_out"] = len(foreshadows)
    (out_path.parent / "merge-log.json").write_text(
        json.dumps(merge_log, ensure_ascii=False, indent=2), encoding="utf-8")
    _write_progress(root, batch_dir, loaded, chunk_meta, stamp)

    stats = {
        "entities_in": sum(len(batch.get("entities", [])) for _, batch in loaded),
        "relations_in": sum(len(batch.get("relations", [])) for _, batch in loaded),
        "foreshadows_in": sum(len(batch.get("foreshadows", [])) for _, batch in loaded),
        "entities_out": len(entities),
        "relations_out": len(relations),
        "chapters_out": len(chapters),
        "chapters_total": total_chapters,
        "foreshadows_out": len(foreshadows),
        "threshold": threshold_chapters,
        "realms": len(realms),
        "families": len(families),
        "excluded_realms": len(excluded_realms),
        "pending_realms": sum(1 for realm in realms if not realm.get("verified")),
        "realm_pending": len(todo),
        "places": len(places),
        "concepts": len(concepts),
        "spatial": len(spatial_relations),
        "spatial_places": spatial_places_added,
        "spatial_nodes": len(map_layout.get("nodes", [])) if map_layout else 0,
        "spatial_regions": len(map_layout.get("regions", [])) if map_layout else 0,
        "chars": data["meta"]["chars"],
        "status_changed": status_changed,
    }
    return data, merge_log, out_path, stats


# ---- 入口执行体 ------------------------------------------------------------


def _origin_hint(key, origins):
    """标注这一项是命令行给的、身份文件里的，还是兜底默认。"""
    source = origins.get(key)
    if source == "meta":
        return "（来自 meta.json）"
    if source == "default":
        if key == "status":
            return "（默认值：连载中的书加 --status 连载中，或写进 meta.json）"
        return "（默认值：写进 meta.json 就不必每次传）"
    return ""


def run_merge(args, script: str) -> int:
    """合并入口的执行体。"""
    import sys

    from novel_atlas.core.book import book_of, emit_json, resolve_profile, write_meta
    from novel_atlas.core.store import write_atlas

    book = book_of(args.book)
    profile, origins = resolve_profile(book, {key: getattr(args, key)
                                              for key in ("title", "author", "genre",
                                                          "platform", "status")})

    # 管线内部会打印进度；结构化输出时把它们赶到标准错误，
    # 标准输出只留最后那一个对象，否则上游拿到的不是合法结构。
    saved_stdout = sys.stdout
    if args.json:
        sys.stdout = sys.stderr

    data, _merge_log, _out, stats = merge_book(
        book,
        out="",
        batches="",
        title=profile["title"],
        author=profile["author"],
        genre=profile["genre"],
        platform=profile["platform"],
        status=profile["status"],
        elapsed=args.elapsed,
        allow_lint_errors=args.allow_lint_errors,
    )

    # 第一次合并把身份写入：之后重跑不再需要任何标注参数
    meta_path = write_meta(book, {key: data["meta"].get(key) for key in
                                  ("title", "author", "genre", "platform", "status")})

    # 按领域生成档案切片：查询与前端都只读切片
    atlas_path = write_atlas(book, data)

    # 层级与分支不会由批次自动生成，也不会被合并推导；整片缺失时地点志与地图分层
    # 会静默退化，所以在合并出口就点出来
    no_taxonomy = [place for place in (data.get("places") or [])
                   if not (isinstance(place.get("level"), int) and place.get("branch"))]

    if args.json:
        sys.stdout = saved_stdout
        emit_json("merge", book, 0,
                  stats=stats, profile=profile, origins=origins,
                  meta_file=meta_path.name,
                  output=None,
                  atlas=str(atlas_path),
                  places_missing_taxonomy=len(no_taxonomy),
                  warnings=None if not no_taxonomy else [
                      f"{len(no_taxonomy)} 个地点缺 level / branch："
                      "先跑 place_levels.py check 看清单，再 write 补能确定的"])
        return 0

    print(f"\n实体    {stats['entities_in']} → {stats['entities_out']}（去重）")
    print(f"关系    {stats['relations_in']} → {stats['relations_out']}（去重）")
    print(f"章节    {stats['chapters_out']} / {stats['chapters_total']}"
          f"（覆盖 {stats['chapters_out'] / max(stats['chapters_total'], 1):.1%}）")
    print(f"伏笔    {stats['foreshadows_in']} → {stats['foreshadows_out']}（去重），"
          f"超期阈值 {stats['threshold']} 章")
    print(f"境界    {stats['realms']}")
    print(f"地点    {stats['places']}　设定 {stats['concepts']}")
    print(f"空间关系 {stats['spatial']} 条（新增地点 {stats['spatial_places']} 个）")
    if stats.get("spatial_nodes"):
        print(f"示意坐标 {stats['spatial_nodes']} 个节点 / "
              f"{stats['spatial_regions']} 个区域")
    print(f"字数    {stats['chars']:,}")
    print(f"状态    {profile['status']}" + _origin_hint("status", origins))

    print(f"身份    {data['meta']['title']} · {data['meta']['genre']}"
          f" · {data['meta']['platform'] or '未标注平台'} → {meta_path.name}")
    print("输出    atlas/（atlas 是唯一数据目录；不再生成 data.json）")
    print(f"切片    {atlas_path.name}/（明细见 manifest.json）")

    if no_taxonomy:
        print(f"提示    {len(no_taxonomy)} 个地点缺 level / branch：先跑 "
              f"place_levels.py --book {book} check 看清单，再 write 补能确定的")
    return 0
