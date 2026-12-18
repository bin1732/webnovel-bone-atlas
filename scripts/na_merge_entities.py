"""实体归并的阶段编排。

四个阶段：

1. 按「正名 + 类型」归并（含新实体的确定性标识派生）；
2. 按别名做关联归组（受人工结论的合并与拆分约束）；
3. 每簇选主记录、合成输出记录、分配全局唯一标识；
4. 建标识映射与正名映射，写合并记录。
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone

from novel_atlas.core.names import norm
from novel_atlas.merge.cluster import UnionFind, alias_stage, build_pool, split_failures
from novel_atlas.merge.overrides import canonical_map, merge_pairs, split_map
from novel_atlas.merge.record import build_head, collect_realm_vals, pick_head

MERGE_LOG_SCHEMA = "1.0"
MAX_SHOWN = 5
MAX_MAIN_GROUPS = 8
PLACEHOLDER_GROUP = "其他"
UNKNOWN_GROUPS = ("无", "不明", "未知", "—", "-")


def merge_entities(batches, overrides=None, generated_at="", with_names=False):
    """按「正名 + 类型」归并，再按别名做第二级归并。

    返回 ``(实体列表, 标识映射, 合并记录)``；``with_names=True`` 时多返回正名映射，
    值为空表示该正名同时对应多个实体，不猜。

    ``generated_at`` 由调用方传入稳定值（内容哈希），保证同输入重复合并字节一致。
    """
    overrides = overrides or {}
    pool, name_merges = build_pool(batches)

    pairs = merge_pairs(overrides)
    union_find = UnionFind(pool, split_map(overrides))
    union_find.apply_merge_pairs(pairs)
    merged_alias, alias_merges, alias_conflicts = alias_stage(union_find, pairs)

    clusters = union_find.groups()
    split_failed = split_failures(union_find, overrides.get("split"))
    canonical_overrides = canonical_map(overrides)

    # 一个实体只该有一套当前修为。别名合并后同一个簇里出现两个不同修为值，
    # 要么是跨批次的正常进阶（以时间线为准），要么是把两个人并成了一条
    realm_conflicts = []

    out, clusters_log = [], []
    name_map = {}
    # 标识映射两遍写入：先让「最终标识就是本簇标识」的簇占位，其余再补。
    # 否则同名两条派生标识相同时，后写的那条（加了后缀）会把基标识覆盖成自己。
    pending_ids = []
    for root, members in sorted(clusters.items(), key=lambda item: min(item[1])):
        members = sorted(members)
        realm_vals = collect_realm_vals(pool, members)
        head_index = pick_head(pool, members, canonical_overrides)
        head = build_head(pool, members, head_index)
        ids = set(head.pop("_ids", set()))
        head.pop("_groups", None)
        head.pop("_freq", None)
        sources = sorted(head.pop("_sources", set()))
        # 全局标识唯一：主记录沿用最早那批的标识，冲突时加后缀
        base = head.get("id") or f"e_{len(out) + 1:03d}"
        final, suffix = base, 2
        while any(item["id"] == final for item in out):
            final = f"{base}_{suffix}"
            suffix += 1
        head["id"] = final
        pending_ids.append((final, ids | {base}))
        # 正名 → 最终标识：引用可以写正名；同一正名落到两个不同的簇时记为歧义，
        # 宁可解析不出来也不静默挑一个
        for member in members:
            key = norm(pool[member].get("name") or "")
            if not key:
                continue
            if key in name_map and name_map[key] != final:
                name_map[key] = None
            else:
                name_map[key] = final
        if len(members) > 1:
            if len(realm_vals) > 1:
                realm_conflicts.append({
                    "final_id": final,
                    "name": head.get("name"),
                    "values": [{"realm": value, "names": sorted(names)}
                               for value, names in realm_vals.items()],
                })
            clusters_log.append({
                "final_id": final,
                "name": head.get("name"),
                "type": head.get("type"),
                "group": head.get("group"),
                "merged_ids": sorted(ids),
                "sources": sources,
                "members": [{"id": pool[member].get("id"),
                             "name": pool[member].get("name"),
                             "aliases": pool[member].get("aliases") or []}
                            for member in members],
            })
        out.append(head)

    if merged_alias:
        print(f"  别名归并 {merged_alias} 组（同一实体在不同批次用了不同名字）")
    if alias_conflicts:
        print(f"  别名跨条目冲突 {len(alias_conflicts)} 处（别名是别人的正名，未合并；"
              f"确属同一人请写进 merge_overrides.json 的 merge 白名单）")
        for conflict in alias_conflicts[:MAX_SHOWN]:
            print(f"    {conflict['owner_name']}({conflict['owner_id']}) 的别名"
                  f"「{conflict['alias']}」= {conflict['target_name']}({conflict['target_id']}) "
                  "的正名")
    if split_failed:
        print(f"  split 未生效 {len(split_failed)} 组（仍在同一个实体里）：")
        for failure in split_failed[:MAX_SHOWN]:
            why = ("正名相同，构建阶段已合并，只能改名或用限定名区分"
                   if failure["reason"] == "same_name"
                   else "经其他别名间接合并，先删掉一侧共享的别名再重跑")
            print(f"    {failure['pair'][0]} ↔ {failure['pair'][1]}"
                  f"（{failure['name']}）：{why}")
    if realm_conflicts:
        print(f"  同一实体并存多个修为值 {len(realm_conflicts)} 处"
              f"（可能是跨批次进阶，也可能是误并；误并请改批次别名或写 split）：")
        for conflict in realm_conflicts[:MAX_SHOWN]:
            values = " / ".join(f"{item['realm']}（{'、'.join(item['names'])}）"
                               for item in conflict["values"])
            print(f"    {conflict['name']}：{values}")

    # 两遍写标识映射：每个最终标识先自映射，再补旧标识
    id_map = {}
    for final, _ in pending_ids:
        id_map.setdefault(final, final)
    for final, ids in pending_ids:
        for old in ids:
            id_map.setdefault(old, final)

    merge_log = {
        "schema_version": MERGE_LOG_SCHEMA,
        "generated_at": generated_at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "batch_count": len(batches),
        "summary": {
            "input_entities": sum(len(batch.get("entities", [])) for _, batch in batches),
            "output_entities": len(out),
            "merged_clusters": len(clusters_log),
            "name_merges": len(name_merges),
            "alias_merges": len(alias_merges),
            "alias_name_conflicts": len(alias_conflicts),
            "split_ineffective": len(split_failed),
            "realm_conflicts": len(realm_conflicts),
            "cooccurrence_blocks": union_find.cooccur_blocks,
        },
        "clusters": clusters_log,
        "name_merges": name_merges,
        "alias_merges": alias_merges,
        "alias_conflicts": alias_conflicts,
        "split_failures": split_failed,
        "realm_conflicts": realm_conflicts,
    }
    if with_names:
        return out, id_map, name_map, merge_log
    return out, id_map, merge_log


def normalize_groups(entities):
    """修正阵营：分批抽取时容易把「所属人物」当成「阵营」填。

    规则：

    1. 阵营等于某个角色名 → 误填了人名，改为该角色自己的阵营或「其他」；
    2. 「无 / 不明 / 空」→ 「其他」；
    3. 阵营数超过 8 个时只保留成员数最多的 8 个，其余并入「其他」；
       但本身有组织实体的阵营一律保留——长篇里几十个门派若被这条上限吞掉，
       势力视图会失效。
    """
    by_name = {norm(entity["name"]): entity for entity in entities}
    person_names = {norm(entity["name"]) for entity in entities
                    if entity.get("type") == "character"}

    for entity in entities:
        group = (entity.get("group") or "").strip()
        if not group or group in UNKNOWN_GROUPS:
            entity["group"] = PLACEHOLDER_GROUP
            continue
        if norm(group) in person_names and norm(group) != norm(entity["name"]):
            owner = by_name.get(norm(group))
            owner_group = (owner.get("group") or "").strip() if owner else ""
            entity["group"] = (owner_group
                               if owner_group and norm(owner_group) not in person_names
                               and owner_group not in UNKNOWN_GROUPS
                               else PLACEHOLDER_GROUP)

    counts = Counter(entity["group"] for entity in entities)
    org_names = {norm(entity["name"]) for entity in entities if entity.get("type") == "org"}
    mains = {group for group, _ in counts.most_common(MAX_MAIN_GROUPS)}
    mains |= {group for group in counts if norm(group) in org_names}
    for entity in entities:
        if entity["group"] not in mains:
            entity["group"] = PLACEHOLDER_GROUP
    return entities
