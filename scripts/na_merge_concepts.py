"""设定归并：按「类别 + 名称」合并，并清理与设定重复的器物实体。"""

from __future__ import annotations

from collections import Counter

from novel_atlas.core.names import norm

DEFAULT_KIND = "technique"
LIST_FIELDS = ("rules", "limits")


def merge_concepts(batches, taken_ids=None):
    """功法、金手指、品阶这类设定按类别加名称归并。"""
    pool, order = {}, []
    for _, batch in batches:
        for concept in batch.get("concepts") or []:
            key = (concept.get("kind") or DEFAULT_KIND, norm(concept.get("name", "")))
            if not key[1]:
                continue
            if key in pool:
                current = pool[key]
                if len(concept.get("desc") or "") > len(current.get("desc") or ""):
                    current["desc"] = concept["desc"]
                for field in LIST_FIELDS:
                    current[field] = list(dict.fromkeys(
                        (current.get(field) or []) + (concept.get(field) or [])))
                first_chapter = concept.get("first_ch")
                if isinstance(first_chapter, int) \
                        and (current.get("first_ch") is None
                             or first_chapter < current["first_ch"]):
                    current["first_ch"] = first_chapter
            else:
                pool[key] = dict(concept)
                order.append(key)

    taken = set(taken_ids or ())
    out = []
    for index, key in enumerate(order, 1):
        concept = pool[key]
        base = concept.get("id") or f"c_{index:03d}"
        final, suffix = base, 2
        while final in taken:
            final = f"{base}_{suffix}"
            suffix += 1
        taken.add(final)
        concept["id"] = final
        out.append(concept)
    return out


def prune_concept_duplicates(entities, relations, concepts):
    """同一件东西既被抽成器物又被抽成设定时，删掉没有关系的那个器物。

    只在器物没有任何关系边时删除——有关系的说明它参与了剧情，保留。
    """
    degree = Counter()
    for relation in relations:
        degree[relation["s"]] += 1
        degree[relation["t"]] += 1
    names = {norm(concept.get("name", "")) for concept in concepts}
    drop = {entity["id"] for entity in entities
            if entity.get("type") == "item" and degree[entity["id"]] == 0
            and norm(entity.get("name", "")) in names}
    if not drop:
        return entities, 0
    return [entity for entity in entities if entity["id"] not in drop], len(drop)
