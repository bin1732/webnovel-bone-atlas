"""境界体系：读取权威体系文件与人工核过的战力时间线。

权威文件分三层：扫描层（机器）、人工层、合成层。这里只读合成后的权威文件，
不再接受旧结构。

分批抽取时遇到的、体系里还没有的境界名记进待处理清单：合并负责收集出现位置，
结论由复核后写在同一条目里。这里不判断一个名字是不是境界，只保证收得全、看得见。
"""

from __future__ import annotations

import json
from pathlib import Path

from novel_atlas.core.names import norm

SCHEMA_VERSION = 3
REALMS_FILE = "realms.json"
PENDING_FILE = "realms.pending.json"
PENDING_SCHEMA = "realms-pending/1"
# 清单里的结论。没写、或写了不认识的值，都按「还没看」处理。
PENDING_STATUS = ("pending", "realm", "alias", "ignore")
TIMELINE_FIELDS = ("ch", "realm", "stage", "note")
UNRANKED = 99


def load_realms(root, batches):
    """返回 ``(境界, 可比域, 排除清单, 战力时间线)``。

    境界体系只来自权威文件。没有它时体系为空：批次里的境界名不在这里凑成体系
    （各批只看十来章，凑出来的顺序不可信），而是由收集函数收进清单。
    """
    spec = Path(root) / REALMS_FILE
    if not spec.exists():
        return [], [], [], {}
    raw = json.loads(spec.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or raw.get("schema_version") != SCHEMA_VERSION:
        raise SystemExit(
            f"{spec} 是旧格式，v3 不再读旧结构：\n"
            f'  python "<SKILL_DIR>/scripts/migrate_realms.py" --book "{root}"')
    realms = raw.get("realms") or []
    families = raw.get("families") or []
    family_ids = {family.get("id") for family in families}
    # 结构契约：族存在、族内「路径 + 层次」唯一。层次不要求连续——
    # 边给不出先后时就是并列，编一个连续序号等于造假。
    seen_position = {}
    for realm in realms:
        realm_id, family = realm.get("id"), realm.get("family")
        if family not in family_ids:
            raise SystemExit(f"{spec}：境界 {realm_id} 的 family {family} 不存在")
        key = (family, realm.get("path") or "", realm.get("rank"))
        if key in seen_position:
            raise SystemExit(f"{spec}：{key} 被 {seen_position[key]} 与 {realm_id} 同时占用")
        seen_position[key] = realm_id

    # 用批次里的信息补首现章与简介（批次看到了更细的首现位置）
    seen = {norm(realm.get("name", "")): realm for realm in realms}
    for _, batch in batches:
        for item in batch.get("realms", []):
            target = seen.get(norm(item.get("name", "")))
            if target is None:
                continue
            if not target.get("first_ch") and item.get("first_ch"):
                target["first_ch"] = item["first_ch"]
            if not target.get("desc") and item.get("desc"):
                target["desc"] = item["desc"]
    print(f"  境界体系 {len(realms)} 级 · {len(families)} 个可比域（来自 realms.json）")
    return realms, families, raw.get("excluded") or [], (raw.get("power_history") or {})


# ---- 待处理清单 ------------------------------------------------------------


def realm_index(realms):
    """返回 ``(标识 → 境界, 名字 → 境界)``；名字含别名。"""
    by_id, by_name = {}, {}
    for realm in realms:
        if realm.get("id"):
            by_id[realm["id"]] = realm
        for name in [realm.get("name"), *(realm.get("aliases") or [])]:
            if name:
                by_name.setdefault(norm(name), realm)
    return by_id, by_name


def find_realm(value, by_id, by_name):
    """战力时间线里的境界值：是体系里的标识或某个境界的名字时返回该境界。"""
    if not isinstance(value, str) or not value.strip():
        return None
    return by_id.get(value) or by_name.get(norm(value))


def collect_pending(batches, realms, excluded=()):
    """批次里不在体系里的境界名 → ``{名字: [出现位置…]}``。

    两处来源：战力时间线里认不出的值；批次境界表里体系没有的名字。
    排除清单里有的名字，扫描时已经判过不是境界，不再收集。
    """
    by_id, by_name = realm_index(realms)
    skip = {norm(item.get("name", "")) for item in excluded}
    found = {}

    def wanted(value):
        return (isinstance(value, str) and value.strip()
                and not find_realm(value, by_id, by_name)
                and norm(value) not in skip)

    for name, batch in batches:
        for entity in batch.get("entities") or []:
            for point in entity.get("power_history") or []:
                value = point.get("realm") if isinstance(point, dict) else None
                if wanted(value):
                    found.setdefault(value.strip(), []).append(
                        {"entity": entity.get("name") or entity.get("id") or "",
                         "ch": point.get("ch"),
                         "note": point.get("note") or "",
                         "batch": name})
        for item in batch.get("realms") or []:
            value = item.get("name") if isinstance(item, dict) else None
            if wanted(value):
                found.setdefault(value.strip(), []).append(
                    {"entity": "", "ch": item.get("first_ch"),
                     "note": item.get("desc") or "", "batch": name})
    return found


def read_pending(root):
    """读清单 → 条目数组。没有清单返回空数组；读不出来就停，不能带着坏文件重写。"""
    target = Path(root) / PENDING_FILE
    if not target.is_file():
        return []
    try:
        items = json.loads(target.read_text(encoding="utf-8"))["items"]
        if not isinstance(items, list) or not all(
                isinstance(item, dict) and item.get("name") for item in items):
            raise ValueError("items 应为数组，每个条目带 name")
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise SystemExit(f"{target} 读不出来（{error}）。先修好或移走这个文件，再重跑 merge")
    return items


def merge_pending(existing, found):
    """把这次收集到的出现位置并进已有清单：出现位置重算，其余字段原样保留。"""
    have = {item["name"]: item for item in existing}
    items = [{**item, "seen": found.get(name, [])} for name, item in have.items()]
    for name in sorted(set(found) - set(have)):
        items.append({"name": name, "status": "pending", "family": None, "rank": None,
                      "stages": [], "alias_of": None, "seen": found[name]})
    return {"schema": PENDING_SCHEMA, "items": items}


def write_pending(root, pending):
    """写清单。没有条目也没有旧文件时不建文件，免得没问题的书多出一个空文件。"""
    target = Path(root) / PENDING_FILE
    if pending["items"] or target.exists():
        target.write_text(json.dumps(pending, ensure_ascii=False, indent=2) + "\n",
                          encoding="utf-8")


def pending_status(item):
    status = (item or {}).get("status") or "pending"
    return status if status in PENDING_STATUS else "pending"


def apply_pending(entities, items, realms):
    """按清单里的结论处理各实体的战力时间线。

    返回 ``(拿掉的条数, 没进体系的名字)``。

    - 认得出的值统一写成境界标识（写了名字也不要紧）；
    - 「是别名」改写到目标境界；
    - 「不是境界」或还没结论的条目不留在档案里；标了「是境界」但名字还没进
      体系文件的，同样先不写。

    第二个返回值是这次扣下、而且结论还没生效的名字（已标「不是境界」的不算）。
    """
    by_id, by_name = realm_index(realms)
    by_item = {item["name"]: item for item in items}
    dropped, waiting = 0, set()
    for entity in entities:
        kept = []
        for point in entity.get("power_history") or []:
            realm = find_realm(point.get("realm"), by_id, by_name)
            if realm is not None:
                point["realm"] = realm["id"]
                kept.append(point)
                continue
            name = point["realm"].strip() if isinstance(point.get("realm"), str) else ""
            item = by_item.get(name)
            if pending_status(item) == "alias":
                target = find_realm(item.get("alias_of"), by_id, by_name)
                if target is not None:
                    point["realm"] = target["id"]
                    kept.append(point)
                    continue
            if name and pending_status(item) != "ignore":
                waiting.add(name)
            dropped += 1
        entity["power_history"] = kept
    return dropped, waiting


def apply_power_history(entities, id_map, realms, realm_timelines):
    """权威文件里的战力时间线是人工核过原文的，优先于批次抽取结果。"""
    if not realm_timelines:
        return 0
    by_id = {entity["id"]: entity for entity in entities}
    applied = 0
    ranks = {realm["id"]: realm.get("rank", UNRANKED) for realm in realms}
    known = set(ranks)
    stages = {realm["id"]: set(realm.get("stages") or []) for realm in realms}
    for old_id, timeline in realm_timelines.items():
        target = by_id.get(id_map.get(old_id, old_id)) or by_id.get(old_id)
        if not target:
            print(f"  ⚠ realms.json 里的 {old_id} 在实体表中不存在，跳过")
            continue
        clean = []
        for point in timeline:
            if point.get("realm") not in known:
                print(f"  ⚠ {target['name']}: 境界 {point.get('realm')} 不在体系中，跳过")
                continue
            if point.get("stage") and stages[point["realm"]] \
                    and point["stage"] not in stages[point["realm"]]:
                print(f"  ⚠ {target['name']}: 小阶段 {point['stage']} "
                      f"不属于 {point['realm']}，跳过")
                continue
            clean.append({key: value for key, value in point.items()
                          if key in TIMELINE_FIELDS})
        # 权威文件只覆盖它分析过的章段，批次里更晚的节点要保留：
        # 按「章号、境界、小阶段」去重合并，人工节点优先。
        # 键里带小阶段：同章同境界换了小阶段是两条事实，不是重复。
        merged = {}
        for point in (target.get("power_history") or []):
            if isinstance(point.get("ch"), int):
                merged[(point["ch"], point.get("realm"), point.get("stage"))] = point
        for point in clean:
            merged[(point["ch"], point.get("realm"), point.get("stage"))] = point
        target["power_history"] = [merged[key] for key in sorted(merged, key=lambda item: item[0])]
        applied += 1
    print(f"  战力时间线 {applied} 人（来自 realms.json）")
    return applied


def order_power_history(entities, realms):
    """时间线按章排；同章的多条按境界层次、再按小阶段的先后排。

    条目只记到章，章内谁先谁后没有数据可查。统一按修为从低到高排，输出才稳定，
    「境界低于前一次记录」也不会把同章换阶段误报成跌境。
    """
    family_of = {realm["id"]: realm.get("family") or "" for realm in realms}
    rank_of = {realm["id"]: realm.get("rank") or 0 for realm in realms}
    stage_order = {realm["id"]: {stage: index
                                 for index, stage in enumerate(realm.get("stages") or [])}
                   for realm in realms}

    def sort_key(point):
        realm_id = point.get("realm")
        # 没写小阶段的排在该境界的具名小阶段之前
        return (point["ch"], family_of.get(realm_id, ""), rank_of.get(realm_id, 0),
                stage_order.get(realm_id, {}).get(point.get("stage"), -1))

    for entity in entities:
        entity["power_history"] = sorted(entity.get("power_history") or [], key=sort_key)


def view_index(families, realms):
    """展示序号：族按首现章，族内按层次、路径、名字。

    这只是「排在页面上第几格」，与语义无关，裁剪后可以随便重排；
    境界自身的层次才是原文事实，任何环节都不许改它。
    """
    family_seq = {}
    ordered_families = sorted(
        families,
        key=lambda family: (family.get("first_ch") is None,
                            family.get("first_ch") or 0,
                            family.get("id") or ""))
    for index, family in enumerate(ordered_families, 1):
        family_seq[family.get("id")] = index
    ordered = sorted(realms, key=lambda realm: (family_seq.get(realm.get("family"), UNRANKED),
                                                realm.get("rank") or 0,
                                                realm.get("path") or "",
                                                realm.get("name") or ""))
    return {realm.get("id"): {"order": index,
                              "family_seq": family_seq.get(realm.get("family"), 0),
                              "path_seq": 0}
            for index, realm in enumerate(ordered, 1) if realm.get("id")}
