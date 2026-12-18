"""地点归并：同名合并，父节点支持名称、标识与势力名解析。"""

from __future__ import annotations

import json
from pathlib import Path

from novel_atlas.core.names import norm

PLACE_OVERRIDES = "place_levels.overrides.json"
PLACE_OVERRIDES_SCHEMA = "place-levels-overrides/1"
# 人工结论里可改的层级字段。人工条目盖过批次值；其余字段不在此文件里管。
PLACE_FIELDS = ("level", "branch", "parent")
OWNER_ATTR = "所属势力"


def read_place_overrides(root):
    """读书目录的地点层级人工结论。没有文件返回空列表，坏文件直接停。"""
    target = Path(root) / PLACE_OVERRIDES
    if not target.is_file():
        return []
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
        items = data.get("items")
        if not isinstance(items, list) or not all(
                isinstance(item, dict) and item.get("id") for item in items):
            raise ValueError("items 应为数组，每条带 id")
        return items
    except (OSError, ValueError, AttributeError, TypeError) as error:
        raise SystemExit(f"{target} 读不出来（{error}）。先修好或移走这个文件，再重跑 merge")


def apply_place_overrides(places, items):
    """把人工结论套到归并且的地点上：按标识命中，只改已知字段，不新建地点。"""
    by_id = {place.get("id"): place for place in places}
    applied = 0
    for item in items:
        target = by_id.get(item.get("id"))
        if target is None:
            continue
        for key in PLACE_FIELDS:
            if key in item:
                target[key] = item[key]
        applied += 1
    return applied


def add_place_overrides(items, additions):
    """把推导结果补进人工结论：只填空缺，已有条目一律不动。"""
    out = [dict(item) for item in items]
    have = {item.get("id") for item in out}
    for entry in additions:
        place_id = entry.get("id")
        if place_id in have:
            continue
        out.append(dict(entry))
        have.add(place_id)
    return out


def write_place_overrides(root, items):
    """写人工结论文件。没有条目且没有旧文件时不建文件。"""
    target = Path(root) / PLACE_OVERRIDES
    if items or target.exists():
        target.write_text(json.dumps({"schema": PLACE_OVERRIDES_SCHEMA, "items": items},
                                     ensure_ascii=False, indent=2) + "\n",
                          encoding="utf-8")


def merge_places(batches, taken_ids=None, entity_names=None):
    """地点按名字归并，父级允许写名字或标识，统一解析成标识。

    模型常把「宗门」写成实体再拿它当地点父节点。这种情况不硬造一个同名地点，
    而是把势力名记进属性、父级置空；之后地点层级工具会用该势力的驻地地点把父级
    回挂过去。父级里永远只写地点标识，不写实体标识。
    """
    pool, order = {}, []
    # 同名地点在不同批次换了标识时，被丢弃的那个标识仍可能被子地点写成父级。
    # 按名字归并后要把这些引用重映射到保留的标识，否则父级会被静默置空。
    id_to_key = {}
    for _, batch in batches:
        for place in batch.get("places") or []:
            key = norm(place.get("name", ""))
            if not key:
                continue
            if place.get("id"):
                id_to_key[str(place["id"])] = key
            if key in pool:
                current = pool[key]
                if len(place.get("desc") or "") > len(current.get("desc") or ""):
                    current["desc"] = place["desc"]
                first_chapter = place.get("first_ch")
                if isinstance(first_chapter, int) \
                        and (current.get("first_ch") is None
                             or first_chapter < current["first_ch"]):
                    current["first_ch"] = first_chapter
                if place.get("parent") and not current.get("parent"):
                    current["parent"] = place["parent"]
                # 层级不是每批都写：先出现的重复行没标时，后出现的能补就补，
                # 否则整片标注会随「哪批先出现」随机丢失。已有值不覆盖。
                for field in ("level", "branch"):
                    if current.get(field) in (None, "") and place.get(field) not in (None, ""):
                        current[field] = place[field]
                if place.get("attrs"):
                    current.setdefault("attrs", {}).update(place["attrs"])
            else:
                pool[key] = dict(place)
                order.append(key)

    taken = set(taken_ids or ())
    ids, name_to_id = {}, {}
    for index, key in enumerate(order, 1):
        place = pool[key]
        base = place.get("id") or f"p_{index:03d}"
        final, suffix = base, 2
        while final in taken:
            final = f"{base}_{suffix}"
            suffix += 1
        taken.add(final)
        place["id"] = final
        ids[key] = final
        name_to_id[key] = final

    place_ids = set(ids.values())
    id_alias = {raw: ids[key] for raw, key in id_to_key.items()}
    for key in order:
        place = pool[key]
        parent = place.get("parent")
        if parent and parent not in place_ids:
            resolved = id_alias.get(parent) or name_to_id.get(norm(parent))
            if resolved:
                place["parent"] = resolved
            elif entity_names and parent in entity_names:
                place.setdefault("attrs", {}).setdefault(OWNER_ATTR, entity_names[parent])
                place["parent"] = None
            else:
                place["parent"] = None
    return [pool[key] for key in order]
