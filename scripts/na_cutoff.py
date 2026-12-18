"""按读者阅读进度截断世界档案。

同一份档案可以投影成任意章节的「当时世界」。规则刻意保守：没有首现章的内容
不进读者档案；未来章节的回收、战力、认知与地图层全部裁掉，避免界面层漏剧透。

注意：这是界面投影，不替代服务端鉴权。静态单文件页面仍可能携带完整数据；
要真正不发布未来内容，应由发布端按截断章生成对应副本。
"""

from __future__ import annotations

import copy
import re

from novel_atlas.foreshadow_rules import threshold
from novel_atlas.merge.realms import view_index

COORD_PREFIX = re.compile(r"ch(\d+)")


def as_int(value, default=None):
    """把章号字段收敛成整数；布尔、字符串一律不认。"""
    if isinstance(value, bool):
        return default
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return default


def first_chapter(item: dict) -> int:
    return as_int(item.get("first_ch"), 0) or 0


def visible_at(item: dict, cutoff: int) -> bool:
    chapter = first_chapter(item)
    return 0 < chapter <= cutoff


def text_at(item: dict, field: str, cutoff: int):
    """按章取安全文本，返回 ``(值, 状态)``，状态为 safe 或 unbounded。

    抽取端写按章安全文本（只含首现章之前的信息），或按章表（章号 → 该章可知文本）。
    老数据只有全书视角的文本，标 unbounded 让界面能提示读者。
    """
    by_chapter = item.get(f"{field}_by_ch")
    if isinstance(by_chapter, dict):
        candidates = []
        for key, value in by_chapter.items():
            chapter = as_int(key)
            if chapter is None:
                try:
                    chapter = int(str(key).strip())
                except (TypeError, ValueError):
                    continue
            if 0 < chapter <= cutoff:
                candidates.append((chapter, value))
        if candidates:
            return max(candidates, key=lambda pair: pair[0])[1], "safe"
    safe = item.get(f"{field}_safe")
    if safe is not None:
        return safe, "safe"
    if field in item:
        return item[field], "unbounded"
    return None, "safe"


def chapter_key(key) -> int:
    """按章表的键对应的章号。

    JSON 里键一定是字符串，不能只认数字类型；解不出来的键按零处理（无法判断，保留），
    与挑选安全文本时的口径一致。
    """
    number = as_int(key)
    if number is None:
        try:
            number = int(str(key).strip())
        except (TypeError, ValueError):
            number = 0
    return number


def apply_text_policy(item: dict, cutoff: int, redact_text) -> dict:
    """处理简介、属性与后期设定；返回新对象，不改动入参。"""
    if not redact_text:
        return item
    out = copy.deepcopy(item)
    if item.get("_structure_only"):
        # 祖先闭包节点只用来撑住地理树，不能带未来章节的文字。
        out["desc"] = ""
        out["attrs"] = {}
        for field in ("desc", "attrs", "lore"):
            out.pop(f"{field}_safe", None)
            out.pop(f"{field}_by_ch", None)
        out.pop("lore", None)
        out["_text_safety"] = {"desc": "hidden", "attrs": "hidden"}
        return out

    flags = {}
    for field in ("desc", "attrs"):
        value, state = text_at(item, field, cutoff)
        if state == "unbounded" and redact_text == "strict":
            out[field] = "" if field == "desc" else {}
            state = "hidden"
        elif value is not None:
            out[field] = value
        flags[field] = state
        # 按章表只留已读章：页面会按进度自己挑，但冻结副本的文件里不该带着未来章的文本。
        by_chapter = item.get(f"{field}_by_ch")
        if isinstance(by_chapter, dict):
            out[f"{field}_by_ch"] = {key: value for key, value in by_chapter.items()
                                     if chapter_key(key) <= cutoff}
    if flags:
        out["_text_safety"] = flags

    # 补充设定是全书视角；按章表只放读者已读到的部分。
    lore_by_chapter = item.get("lore_by_ch")
    if isinstance(lore_by_chapter, dict):
        out["lore_by_ch"] = {key: value for key, value in lore_by_chapter.items()
                             if chapter_key(key) <= cutoff}
    lore = item.get("lore")
    if isinstance(lore, list):
        out["lore"] = [entry for entry in lore
                       if not isinstance(entry, dict)
                       or first_chapter(entry) <= cutoff
                       or entry.get("ch") is None
                       or (as_int(entry.get("ch")) or 0) <= cutoff]
    return out


def close_place_ancestors(source: list[dict], visible: list[dict]) -> list[dict]:
    """补全可见地点的祖先链，避免投影后父级悬空、路径到不了一级。

    祖先本身还没在读者进度里出现，因此只保留结构性字段并打上标记：
    界面能画出树，但不会提前泄露未来地点设定。
    """
    by_id = {place.get("id"): place for place in source}
    out = list(visible)
    ids = {place.get("id") for place in out}
    for place in list(visible):
        current = place
        seen = {place.get("id")}
        while current.get("parent") and current["parent"] not in ids:
            parent_id = current["parent"]
            if parent_id in seen:
                break
            seen.add(parent_id)
            ancestor = by_id.get(parent_id)
            if ancestor is None:
                break
            stub = apply_text_policy({**ancestor, "_structure_only": True}, 0, True)
            out.append(stub)
            ids.add(parent_id)
            current = stub
    out.sort(key=lambda place: (place.get("level") or 0, str(place.get("id") or "")))
    return out


def close_entity_ancestors(source: list[dict], visible: list[dict], cutoff: int,
                           redact_text) -> list[dict]:
    """补全可见实体的父级链（势力归属），避免投影后父级悬空。

    与地点闭包同构：祖先还在读者进度之外，只保留结构性字段，走同样的文本安全策略。
    """
    by_id = {entity.get("id"): entity for entity in source}
    out = list(visible)
    ids = {entity.get("id") for entity in out}
    for entity in list(visible):
        current = entity
        seen = {entity.get("id")}
        while current.get("parent") and current["parent"] not in ids:
            parent_id = current["parent"]
            if parent_id in seen:
                break
            seen.add(parent_id)
            ancestor = by_id.get(parent_id)
            if ancestor is None:
                break
            stub = apply_text_policy({**ancestor, "_structure_only": True}, cutoff, redact_text)
            stub["power_history"] = [point for point in (stub.get("power_history") or [])
                                     if (as_int(point.get("ch"), 0) or 0) <= cutoff]
            stub["last_ch"] = None
            out.append(stub)
            ids.add(parent_id)
            current = stub
    return out


def evidence_chapter(evidence) -> int | None:
    if not isinstance(evidence, dict):
        return None
    return as_int(evidence.get("ch"))


def coordinate_chapter(evidence) -> int | None:
    """关系证据条目的章号：坐标对象，兼容纯坐标字符串。"""
    raw = evidence.get("coordinate") if isinstance(evidence, dict) else evidence
    match = COORD_PREFIX.match(str(raw or ""))
    return int(match.group(1)) if match else None


def cut_relation(relation: dict, cutoff: int) -> dict | None:
    """关系的证据只留已读章；证据全在未来时整条不进投影。

    与空间关系同一口径：证据是未来章，说明这条关系在当前进度里还没有原文支撑。
    没写证据的老数据原样保留。
    """
    evidence = relation.get("evidence")
    if not isinstance(evidence, list) or not evidence:
        return relation
    kept = [item for item in evidence
            if coordinate_chapter(item) is None or coordinate_chapter(item) <= cutoff]
    if not kept:
        return None
    return {**relation, "evidence": kept}


def foreshadow_status(item: dict, live: int, limit: int) -> str:
    if item.get("status") == "dropped":
        return "dropped"
    payoff = item.get("payoff_ch")
    if payoff and payoff != item.get("plant_ch"):
        return "paid"
    last = as_int(item.get("last_mention_ch")) or as_int(item.get("plant_ch")) or 0
    return "overdue" if live - last > limit else "planted"


def reader_meta(data: dict, cutoff: int | None = None) -> dict:
    """读者视角的进度描述。"""
    total = as_int((data.get("meta") or {}).get("chapters"), 0) or 0
    analyzed = as_int(((data.get("meta") or {}).get("coverage") or {}).get("chapters_done"), 0) or 0
    chapter_max = max([as_int(chapter.get("ch"), 0) or 0
                       for chapter in data.get("chapters") or []] + [analyzed, 1])
    cutoff = max(1, min(cutoff or chapter_max, chapter_max))
    return {
        "cutoff_ch": cutoff,
        "analyzed_ch": analyzed or chapter_max,
        "chapter_max": chapter_max,
        "total_chapters": total,
        "analysis_complete": bool(total and analyzed >= total),
        "is_spoiler_safe": cutoff < chapter_max,
    }


def cut_map_layout(layout: dict, visible_places: set, cutoff: int,
                   visible_entities=None) -> dict:
    """只保留读者已经读到的地图节点、区域、路线、势力面与贴图。"""
    out = copy.deepcopy(layout)
    out["nodes"] = [node for node in (out.get("nodes") or [])
                    if node.get("place") in visible_places]

    visible_region_ids = set()
    regions = []
    for region in out.get("regions") or []:
        layer = region.get("layer")
        if layer and layer not in visible_places:
            continue
        regions.append(region)
        if region.get("id"):
            visible_region_ids.add(region["id"])
    out["regions"] = regions

    out["routes"] = [route for route in (out.get("routes") or [])
                     if route.get("s") in visible_places and route.get("t") in visible_places]

    terrain = out.get("terrain")
    if isinstance(terrain, dict):
        def keeps_region(item):
            reference = item.get("region")
            return not reference or reference in visible_region_ids

        out["terrain"] = {
            "ridges": [item for item in (terrain.get("ridges") or []) if keeps_region(item)],
            "rivers": [item for item in (terrain.get("rivers") or []) if keeps_region(item)],
            "lakes": [item for item in (terrain.get("lakes") or []) if keeps_region(item)],
            "islets": terrain.get("islets") or [],
        }

    atlas = out.get("atlas")
    if isinstance(atlas, dict):
        atlas = copy.deepcopy(atlas)
        stamps = []
        for stamp in atlas.get("stamps") or []:
            attach = stamp.get("attach")
            if attach and attach not in visible_places:
                continue
            layer = stamp.get("layer")
            if layer and layer not in visible_places:
                continue
            stamps.append(stamp)
        atlas["stamps"] = stamps
        markers = atlas.get("markers")
        if isinstance(markers, dict):
            atlas["markers"] = {key: value for key, value in markers.items()
                                if key in visible_places}
        out["atlas"] = atlas

    # 势力面是叠加层：势力还没登场就不画，控制的地点也只留已读到的。
    if isinstance(out.get("political_regions"), list):
        orgs = visible_entities or set()
        kept = []
        for region in out["political_regions"]:
            if not isinstance(region, dict) or region.get("org") not in orgs:
                continue
            if isinstance(region.get("places"), list):
                region["places"] = [value for value in region["places"]
                                    if value in visible_places]
            has_polygon = isinstance(region.get("polygon"), list) and len(region["polygon"]) >= 3
            if not has_polygon and not region.get("places"):
                continue        # 没有手写边界，可见地点又一个不剩：画不出来
            kept.append(region)
        out["political_regions"] = kept

    def slice_chapter(item):
        return (as_int(item.get("ch")) or as_int(item.get("first_ch"))
                or as_int(item.get("start_ch")) or 0)

    if isinstance(out.get("time_slices"), list):
        out["time_slices"] = [item for item in out["time_slices"]
                              if 0 < slice_chapter(item) <= cutoff]
    if isinstance(out.get("map_layout"), dict):
        inner = out["map_layout"]
        if isinstance(inner.get("time_slices"), list):
            inner["time_slices"] = [item for item in inner["time_slices"]
                                    if 0 < slice_chapter(item) <= cutoff]
    return out


def filter_data(data: dict, cutoff: int | None = None, *, redact_text=True) -> dict:
    """返回只包含第 1 至截断章读者可知内容的数据副本。

    ``redact_text``：真值优先用按章安全文本，老数据只有全书视角时保留原文并标记；
    严格模式直接隐藏没有安全版本的文本，并去掉未回收伏笔的备注；假值不处理文字。

    除了按首现章过滤条目，几类不带章号、却可能写着后文的内容也一并处理：
    关系证据只留已读章；读者进度还没到回收章的伏笔去掉备注；按章表只留已读章；
    地图的势力面按势力实体的首现章裁。
    """
    meta = reader_meta(data, cutoff)
    limit = meta["cutoff_ch"]
    out = copy.deepcopy(data)

    entities = []
    entity_ids = set()
    for entity in out.get("entities") or []:
        if not visible_at(entity, limit):
            continue
        entity = apply_text_policy(entity, limit, redact_text)
        entity["power_history"] = [point for point in (entity.get("power_history") or [])
                                   if (as_int(point.get("ch"), 0) or 0) <= limit]
        last = as_int(entity.get("last_ch"))
        if last is not None and last > limit:
            # 读者还没读到退场；不提前泄露「最后出现章」。
            entity["last_ch"] = None
        entities.append(entity)
        entity_ids.add(entity.get("id"))
    # 实体父级也要做祖先闭包：否则被保留实体的父级指向已截断的实体时，校验会报悬空引用。
    out["entities"] = close_entity_ancestors(out.get("entities") or [], entities,
                                             limit, redact_text)
    # 闭包补进来的祖先不是可见实体，不能进可见集合（关系仍按可见集合过滤）。

    out["relations"] = [
        relation for relation in (cut_relation(item, limit) for item in out.get("relations") or [])
        if relation is not None and (as_int(relation.get("first_ch"), 0) or 0) <= limit
        and relation.get("s") in entity_ids and relation.get("t") in entity_ids
    ]

    out["chapters"] = [chapter for chapter in out.get("chapters") or []
                       if (as_int(chapter.get("ch"), 0) or 0) <= limit]
    for chapter in out["chapters"]:
        chapter["battles"] = [battle for battle in (chapter.get("battles") or [])
                              if battle.get("a") in entity_ids and battle.get("b") in entity_ids]

    foreshadows = []
    for item in out.get("foreshadows") or []:
        if (as_int(item.get("plant_ch"), 0) or 0) > limit:
            continue
        item = copy.deepcopy(item)
        payoff = as_int(item.get("payoff_ch"))
        if payoff is not None and payoff > limit:
            item["payoff_ch"] = None
            item["payoff_evidence"] = None
        last = as_int(item.get("last_mention_ch"))
        if last is not None and last > limit:
            item["last_mention_ch"] = None
            if "last_mention_quote" in item:
                item["last_mention_quote"] = None
        # 备注按契约放的是回收期的真相；读者进度没到回收章时带着就是剧透。
        if redact_text and (redact_text == "strict" or (
                item.get("payoff_ch") is None and limit < meta["chapter_max"])):
            item.pop("note", None)
        # 状态按读者进度派生，不能用全书分析时的快照。
        item["status"] = foreshadow_status(item, limit, threshold(limit, meta["total_chapters"]))
        foreshadows.append(item)
    out["foreshadows"] = foreshadows

    knowledge = []
    for item in out.get("knowledge") or []:
        truth = as_int(item.get("truth_ch"), 0) or 0
        known = as_int(item.get("reader_known_ch"), truth) or truth
        # 没有真相章的认知记录无从判断读者何时可知，不进投影。
        if truth <= 0 or truth > limit or known > limit:
            continue
        item = copy.deepcopy(item)
        item["known_by"] = [entry for entry in (item.get("known_by") or [])
                            if (as_int(entry.get("ch"), 0) or 0) <= limit
                            and entry.get("entity") in entity_ids]
        knowledge.append(item)
    out["knowledge"] = knowledge

    source_places = out.get("places") or []
    visible_places = []
    for place in source_places:
        # 地理分支容器没有剧情首现章；它们必须留下，否则所有子树会掉回旧根。
        if not place.get("virtual") and not visible_at(place, limit):
            continue
        visible_places.append(place)
    places = []
    place_ids = set()
    for place in close_place_ancestors(source_places, visible_places):
        places.append(apply_text_policy(place, limit, redact_text))
        place_ids.add(place.get("id"))
    out["places"] = places
    out["spatial_relations"] = [
        relation for relation in out.get("spatial_relations") or []
        if (as_int(relation.get("first_ch"), 0) or 0) <= limit
        and relation.get("s") in place_ids and relation.get("t") in place_ids
        and (evidence_chapter(relation.get("evidence")) or limit) <= limit
    ]

    out["concepts"] = [apply_text_policy(item, limit, redact_text)
                       for item in out.get("concepts") or [] if visible_at(item, limit)]

    # 境界同样是全书视角：某级之后还有几个大境界，不能贴在早期章首页。
    # 但已读章节的战力时间线可能引用首现章偏晚的境界，这类境界只作为结构性定义保留。
    used_realms = {point.get("realm") for entity in entities
                   for point in (entity.get("power_history") or []) if point.get("realm")}
    realms = []
    for realm in out.get("realms") or []:
        if first_chapter(realm) > limit and realm.get("id") not in used_realms:
            continue
        if first_chapter(realm) > limit:
            realm = {**realm, "_structure_only": True}
        realms.append(apply_text_policy(realm, limit, redact_text))
    # 层次是原文事实，裁剪不许改它；能重排的只有展示序号。
    out["realms"] = realms
    out["view_index"] = view_index(out.get("families") or [], realms)
    out["volumes"] = [volume for volume in out.get("volumes") or []
                      if (as_int(volume.get("first_ch"), 0) or 1) <= limit]

    if isinstance(out.get("map_layout"), dict):
        out["map_layout"] = cut_map_layout(out["map_layout"], place_ids, limit,
                                           visible_entities=entity_ids)

    if "anomalies" in out:
        kept = []
        for item in out.get("anomalies") or []:
            span = item.get("chapter_range") or []
            if span:
                end = as_int(span[-1], 0) or 0
                if end and end > limit:
                    continue
            spoiled = False
            for evidence in item.get("evidence") or []:
                if not isinstance(evidence, dict):
                    continue
                chapter = as_int(evidence.get("ch"))
                if chapter is None:
                    match = COORD_PREFIX.match(str(evidence.get("coordinate") or ""))
                    chapter = int(match.group(1)) if match else None
                if chapter is not None and chapter > limit:
                    spoiled = True
                    break
            if not spoiled:
                kept.append(item)
        out["anomalies"] = kept

    # 冻结副本的覆盖章数就是截断章：投影后的档案不应声称自己覆盖了更多章。
    if isinstance(out.get("meta"), dict):
        source_chapter_max = meta["chapter_max"]
        coverage = out["meta"].setdefault("coverage", {})
        total = meta["total_chapters"]
        coverage["chapters_done"] = limit
        if total:
            coverage["chapters_skipped"] = max(0, total - limit)
        meta["analyzed_ch"] = limit
        meta["chapter_max"] = max(
            limit,
            max([as_int(chapter.get("ch"), 0) or 0 for chapter in out.get("chapters") or []] + [0]),
        )
        meta["analysis_complete"] = bool(total and limit >= total)
        meta["is_spoiler_safe"] = limit < source_chapter_max

    out["_reader"] = meta
    return out
