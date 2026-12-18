"""合并后的引用清理：断链关系、章节引用、势力树断链与成环。"""

from __future__ import annotations


def drop_dangling_relations(relations, alive):
    """丢掉指向不存在实体的关系。"""
    before = len(relations)
    kept = [relation for relation in relations
            if relation["s"] in alive and relation["t"] in alive]
    if before != len(kept):
        print(f"  清理断链关系 {before - len(kept)} 条")
    return kept


def drop_unknown_chapter_refs(chapters, entity_ids, foreshadow_ids):
    """引用不到实体的标识从章节里剔除，否则校验器直接报错。

    剔除不是正常路径（批次校验会先拦），所以打印条数：伏笔还没有标识映射，
    归并后被删掉的引用只能靠这行输出被发现，不能再静默。
    """
    dropped_entities = dropped_foreshadows = 0
    for chapter in chapters:
        entities = [item for item in (chapter.get("new_entities") or [])
                    if item in entity_ids]
        foreshadows = [item for item in (chapter.get("new_foreshadows") or [])
                       if item in foreshadow_ids]
        dropped_entities += len(chapter.get("new_entities") or []) - len(entities)
        dropped_foreshadows += len(chapter.get("new_foreshadows") or []) - len(foreshadows)
        chapter["new_entities"], chapter["new_foreshadows"] = entities, foreshadows
    if dropped_entities or dropped_foreshadows:
        print(f"  清理断链章节引用：实体 {dropped_entities} 条 · "
              f"伏笔 {dropped_foreshadows} 条")


def repair_entity_parents(entities, alive):
    """势力树断链：父级指向不存在实体时清空；父级链成环时断开。"""
    for entity in entities:
        if entity.get("parent") and entity["parent"] not in alive:
            entity["parent"] = None

    parent_of = {entity["id"]: entity.get("parent") for entity in entities}
    for entity in entities:
        seen, current = set(), entity["id"]
        while current and current in parent_of and current not in seen:
            seen.add(current)
            current = parent_of[current]
            if current == entity["id"]:
                entity["parent"] = None
                print(f"  ⚠ {entity['name']} 的 parent 链成环，已断开")
                break
