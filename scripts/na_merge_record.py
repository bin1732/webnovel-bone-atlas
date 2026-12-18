"""单条实体的合并：字段吸收、时间线排序、簇内主记录与输出记录。"""

from __future__ import annotations

from collections import Counter

from novel_atlas.core.names import norm

DEFAULT_GROUP = "其他"
UNSET_FIRST_CHAPTER = 10 ** 9


def new_record(entity, source=""):
    record = dict(entity)
    record.setdefault("parent", None)
    record.setdefault("attrs", {})
    record.setdefault("power_history", [])
    record.setdefault("aliases", [])
    record.setdefault("_freq", 0)
    record["_groups"] = Counter([entity.get("group") or DEFAULT_GROUP])
    record["_last_group"] = (entity.get("group") or "").strip() or None
    if record["_last_group"] == DEFAULT_GROUP:
        record["_last_group"] = None
    record["_ids"] = {entity.get("id")} - {None}
    record["_sources"] = {source} - {""}
    return record


def absorb(current, entity, source=""):
    """把后一条的信息补进当前记录，保留更全的那份。"""
    if len(entity.get("desc") or "") > len(current.get("desc") or ""):
        current["desc"] = entity["desc"]
    current["aliases"] = list(dict.fromkeys(
        (current.get("aliases") or []) + (entity.get("aliases") or [])))

    first_chapter = entity.get("first_ch")
    if isinstance(first_chapter, int) \
            and (current.get("first_ch") is None or first_chapter < current["first_ch"]):
        current["first_ch"] = first_chapter

    # 退场章：只要后续批次仍认为「未退场」，就清掉早批次的误判
    if entity.get("last_ch") is None:
        current["last_ch"] = None
    elif current.get("last_ch") is not None:
        current["last_ch"] = max(current["last_ch"], entity["last_ch"])
    else:
        current["last_ch"] = entity["last_ch"]
    last_chapter = entity.get("last_ch")
    if isinstance(last_chapter, int) \
            and (current.get("last_ch") is None or last_chapter > current["last_ch"]):
        current["last_ch"] = last_chapter

    if entity.get("attrs"):
        current.setdefault("attrs", {}).update(entity["attrs"])
    for point in (entity.get("power_history") or []):
        if isinstance(point.get("ch"), int) \
                and point not in current.setdefault("power_history", []):
            current["power_history"].append(point)
    if entity.get("parent") and not current.get("parent"):
        current["parent"] = entity["parent"]

    current.setdefault("_groups", Counter())[entity.get("group") or DEFAULT_GROUP] += 1
    group = (entity.get("group") or "").strip()
    if group and group != DEFAULT_GROUP:
        # 后出现的批次更接近「当前所属」；吸收按批次顺序调用
        current["_last_group"] = group
    current["_freq"] = current.get("_freq", 0) + entity.get("_freq", 0)
    current.setdefault("_ids", set()).update({entity.get("id")} - {None})
    current.setdefault("_sources", set()).update(entity.get("_sources") or set())
    current.setdefault("_sources", set()).update({source} - {""})


def sort_history(history):
    """时间线去重并按章排序。

    同一章在相邻批次里常被各记一次（同一实体、同一境界，只有备注详略不同）。
    按「章号、境界、小阶段」合并，保留备注最长的那条——备注长的信息多，
    且不改变境界事实。
    """
    merged = {}
    for point in history:
        if not isinstance(point, dict) or not isinstance(point.get("ch"), int):
            continue
        key = (point["ch"], point.get("realm"), point.get("stage"))
        previous = merged.get(key)
        if previous is None or len(point.get("note") or "") > len(previous.get("note") or ""):
            merged[key] = point
    return sorted(merged.values(), key=lambda item: item["ch"])


def looks_like_alias_bucket(record, owner_name):
    """目标记录只是「别名桶」，还是另有独立记载的人物？

    别名恰好等于别人正名时，两种可能：同一人（主角绰号等于外人眼中的主角），
    或两个人。宁可少并不可错并，因此：目标没有独立简介、或简介里点名了归属者，
    才视为别名桶；其余一律当独立人物，交给人工合并白名单裁决。
    """
    desc = norm(record.get("desc") or "")
    if not desc:
        return True
    owner = norm(owner_name or "")
    return bool(owner) and owner in desc


def pick_head(pool, members, canonical):
    """主记录：出现频次高优先，其次首现章早，再次批次靠前；人工指定可覆盖。"""
    def rank(index):
        record = pool[index]
        first_chapter = record.get("first_ch")
        return (-record.get("_freq", 0),
                first_chapter if isinstance(first_chapter, int) else UNSET_FIRST_CHAPTER,
                index)

    head_index = min(members, key=rank)
    for cluster_id, wanted in (canonical or {}).items():
        cluster_ids = {pool[member].get("id") for member in members}
        cluster_ids |= {item for member in members
                        for item in (pool[member].get("_ids") or set())}
        if cluster_id in cluster_ids or wanted in cluster_ids:
            hit = next((member for member in members
                        if pool[member].get("id") == wanted), None)
            if hit is not None:
                head_index = hit
    return head_index


def collect_realm_vals(pool, members):
    """簇内各成员自己的修为值。

    吸收会就地改主记录的属性，之后再读拿不到原值，所以先收。
    """
    realm_vals = {}
    if len(members) > 1:
        for member in members:
            value = ((pool[member].get("attrs") or {}).get("修为") or "").strip()
            if value:
                realm_vals.setdefault(norm(value), set()).add(pool[member].get("name"))
    return realm_vals


def build_head(pool, members, head_index):
    """把簇内成员合成一条输出记录（不含最终标识与内部临时字段的清理）。"""
    head = dict(pool[head_index])
    head["_freq"] = sum(pool[member].get("_freq", 0) for member in members)
    head["_groups"] = Counter()
    head["_ids"] = set()
    head["_sources"] = set()
    for index in members:
        record = pool[index]
        head["_groups"].update(record.get("_groups") or Counter())
        head["_ids"].update(record.get("_ids") or set())
        head["_sources"].update(record.get("_sources") or set())
        if index != head_index:
            # 吸收只补字段，不覆盖主记录身份；频率在最后统一回写
            absorb(head, record, "")

    # 阵营表示「当前所属」：取主记录在构建阶段累计到的最后一次阵营，
    # 避免被并进来的别名实体覆盖；都没有时退回频次最高
    head["group"] = (pool[head_index].get("_last_group")
                     or head["_groups"].most_common(1)[0][0])
    head.pop("_last_group", None)

    # 被合并掉的正名也要能搜到：全部成员正名与别名一起进别名表
    all_names = [pool[member].get("name") for member in members]
    all_names += [alias for member in members
                  for alias in (pool[member].get("aliases") or [])]
    head["aliases"] = [alias for alias in dict.fromkeys(
        item for item in all_names if item and norm(item) != norm(head["name"]))]
    head["power_history"] = sort_history(head.get("power_history", []))
    return head
