"""跨集合引用与父级成环。

这些规则要同时看引用方与被引用方，所以统一收索引后按引用方逐类检查；
成环检查直接沿父级走。
"""

from __future__ import annotations

from novel_atlas.validate.common import num


def check_relation_refs(data, report, index):
    """关系端点、章节新登场与战斗记录的引用。"""
    entities, foreshadows = index.ent, index.fs
    for relation in data.get("relations") or []:
        if relation.get("s") not in entities:
            report.err("规则1", f"关系起点不存在：{relation.get('s')}")
        if relation.get("t") not in entities:
            report.err("规则1", f"关系终点不存在：{relation.get('t')}")
        if (relation.get("s") in entities and relation.get("t") in entities
                and relation.get("s") == relation.get("t")):
            report.err("规则1", f"自环关系：{relation.get('s')}")
    for chapter in data.get("chapters") or []:
        for entity_id in chapter.get("new_entities") or []:
            if entity_id not in entities:
                report.err("规则1", f"ch{chapter.get('ch')} 的 new_entities 引用不存在：{entity_id}")
        for foreshadow_id in chapter.get("new_foreshadows") or []:
            if foreshadow_id not in foreshadows:
                report.err("规则1", f"ch{chapter.get('ch')} 的 new_foreshadows 引用不存在："
                                    f"{foreshadow_id}")
        for position, battle in enumerate(chapter.get("battles") or []):
            if not isinstance(battle, dict):
                report.err("规则1", f"ch{chapter.get('ch')} battles[{position}] 不是对象")
                continue
            # 旧批次写成了 s/t，契约要求 a/b；显式拒绝，避免静默漏掉。
            if "s" in battle or "t" in battle:
                report.err("规则1", f"ch{chapter.get('ch')} battles[{position}] "
                                    "使用了旧字段 s/t，应为 a/b")
            for side in ("a", "b"):
                if battle.get(side) not in entities:
                    report.err("规则1", f"ch{chapter.get('ch')} battles[{position}] 的 "
                                        f"{side}={battle.get(side)} 不是已有实体")
                elif entities[battle[side]].get("type") != "character":
                    report.err("规则6", f"ch{chapter.get('ch')} battles[{position}] 的 "
                                        f"{side}={battle[side]} "
                                        f"type={entities[battle[side]].get('type')}，"
                                        "battles 只允许 character↔character")
            if battle.get("a") and battle.get("a") == battle.get("b"):
                report.err("规则1", f"ch{chapter.get('ch')} battles[{position}] "
                                    f"双方相同：{battle.get('a')}")
            if battle.get("gap") is not None and not num(battle.get("gap")):
                report.err("规则1", f"ch{chapter.get('ch')} battles[{position}] gap 不是数字")


def check_place_refs(data, report, index):
    """地点父级与地点简介。"""
    places = index.place
    for place in data.get("places") or []:
        if place.get("parent") and place["parent"] not in places:
            report.err("规则1", f"地点 {place.get('id')} 的 parent 不存在：{place['parent']}")
        # 虚拟容器与投影补的祖先桩都不带剧情文字，空简介是正常形态。
        if (not place.get("desc") and not place.get("virtual")
                and not place.get("_structure_only")):
            report.err("字段", f"地点 {place.get('name')} 缺少 desc")


def check_entity_parents(data, report, index):
    """实体父级。"""
    for entity in data.get("entities") or []:
        if entity.get("parent") and entity["parent"] not in index.ent:
            report.err("规则1", f"实体 {entity.get('id')} 的 parent 不存在：{entity['parent']}")


def check_cycles(data, report, index):
    """父级链成环。"""
    for label, mapping in (("地点", index.place), ("实体", index.ent)):
        for identifier in mapping:
            seen = set()
            current = identifier
            while current and current in mapping:
                if current in seen:
                    report.err("规则7", f"{label} parent 链成环：{identifier}")
                    break
                seen.add(current)
                current = mapping[current].get("parent")
