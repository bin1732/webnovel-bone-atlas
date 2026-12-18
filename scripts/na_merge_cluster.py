"""实体的分簇：先按「正名 + 类型」归并，再按别名做关联归组。

合并的边界都收在这里：同名同类型视为同一实体、「某氏」泛名按阵营分开、
共享别名的实体合并、别名恰是别人正名时只记冲突、同批同现过的簇不再并。
"""

from __future__ import annotations

from collections import Counter

from novel_atlas.core.names import GENERIC_NAME_RE, entity_id, is_generic_alias, norm
from novel_atlas.merge.record import absorb, looks_like_alias_bucket, new_record

DEFAULT_TYPE = "character"
MIN_NAME_FOR_SUMMARY = 2


def build_pool(batches):
    """第一级：按「正名 + 类型」归并。返回 ``(候选池, 同名合并记录)``。"""
    pool, index = [], {}
    name_merges = []
    for source, batch in batches:
        hints = set()
        for relation in batch.get("relations", []):
            hints.add(relation.get("s"))
            hints.add(relation.get("t"))
        summary_hits = Counter()
        for chapter in batch.get("chapters", []):
            text = chapter.get("summary") or ""
            for entity in batch.get("entities", []):
                for name in [entity.get("name")] + list(entity.get("aliases") or []):
                    if name and len(name) >= MIN_NAME_FOR_SUMMARY and name in text:
                        summary_hits[entity.get("id")] += 1
        for entity in batch.get("entities", []):
            name = norm(entity.get("name", ""))
            if not name:
                continue
            entity = dict(entity)
            # 新实体可以不写标识：按名字加类型派生，同一实体在同一本书里
            # 永远得到同一个标识，不必依赖抽取端的记忆
            if not entity.get("id"):
                entity["id"] = entity_id(entity.get("name"), entity.get("type"))
            entity["_freq"] = (summary_hits.get(entity.get("id"), 0)
                               + (1 if entity.get("id") in hints else 0))
            key = (name, entity.get("type") or DEFAULT_TYPE)
            if key in index:
                current = pool[index[key]]
                if GENERIC_NAME_RE.match(name) \
                        and (entity.get("group") or "") != (current.get("group") or ""):
                    # 同名的「某氏」分属两府，各留各的
                    pool.append(new_record(entity, source))
                    index[key] = len(pool) - 1
                    continue
                name_merges.append({
                    "name": entity.get("name"), "type": entity.get("type"),
                    "kept_id": current.get("id"), "merged_id": entity.get("id"),
                    "source": source,
                })
                absorb(current, entity, source)
            else:
                index[key] = len(pool)
                pool.append(new_record(entity, source))
    return pool, name_merges


class UnionFind:
    """簇的并查集：拆分黑名单与「同批同现」都在合并时拦。"""

    def __init__(self, pool, split):
        self.pool = pool
        self.split = split
        self.parent = list(range(len(pool)))
        # 同一批次里同时出场的两个标识一定是两个人：别名合并若把这两个簇连起来，
        # 说明这个别名在两人之间共用，宁可少并
        self.sources = [set(entity.get("_sources") or set()) for entity in pool]
        self.cooccur_blocks = 0
        self.id_to_idx = {}
        for index, entity in enumerate(pool):
            for ident in (entity.get("id"), *(entity.get("_ids") or set())):
                if ident:
                    self.id_to_idx[ident] = index

    def find(self, node):
        while self.parent[node] != node:
            self.parent[node] = self.parent[self.parent[node]]
            node = self.parent[node]
        return node

    def union(self, left, right, force=False, allow_cooccur=False):
        root_left, root_right = self.find(left), self.find(right)
        if root_left == root_right:
            return False
        ids_left = set(self.pool[root_left].get("_ids") or set()) | {self.pool[root_left].get("id")}
        ids_right = set(self.pool[root_right].get("_ids") or set()) | {self.pool[root_right].get("id")}
        if any(item in self.split.get(other, set()) or other in self.split.get(item, set())
               for item in ids_left for other in ids_right):
            return False
        if not (force or allow_cooccur) and self.sources[root_left] & self.sources[root_right]:
            self.cooccur_blocks += 1
            return False
        root = min(root_left, root_right)
        self.parent[max(root_left, root_right)] = root
        self.sources[root] = self.sources[root_left] | self.sources[root_right]
        return True

    def apply_merge_pairs(self, pairs):
        for pair in pairs:
            if pair[0] in self.id_to_idx and pair[1] in self.id_to_idx:
                self.union(self.id_to_idx[pair[0]], self.id_to_idx[pair[1]], force=True)

    def groups(self):
        clusters = {}
        for index in range(len(self.pool)):
            clusters.setdefault(self.find(index), []).append(index)
        return clusters


def alias_stage(union_find, merge_pairs):
    """第二级：按别名合并。

    返回 ``(合并数, 别名合并记录, 别名冲突记录)``。
    """
    pool = union_find.pool
    name_to_idx = {}
    for index, entity in enumerate(pool):
        name_to_idx.setdefault(norm(entity.get("name", "")), index)

    alias_owner = {}
    for index, entity in enumerate(pool):
        for alias in entity.get("aliases") or []:
            normalized = norm(alias)
            if is_generic_alias(normalized):
                continue
            alias_owner.setdefault(normalized, set()).add(index)

    merged_alias = 0
    alias_merges = []
    alias_conflicts = []
    for normalized, owners in alias_owner.items():
        target = name_to_idx.get(normalized)
        # 别名对别名：共用一个非通用别名的实体直接合并
        members = sorted(owners)
        if len(members) > 1:
            for other in members[1:]:
                if union_find.union(members[0], other):
                    alias_merges.append({
                        "alias": normalized,
                        "merged_name": pool[other].get("name"),
                        "merged_id": pool[other].get("id"),
                        "target_name": pool[members[0]].get("name"),
                        "target_id": pool[members[0]].get("id"),
                    })
                    merged_alias += 1
        if target is None or target in members:
            continue
        # 别名恰好是另一个实体的正名：可能是绰号桶，也可能是另一个人。
        # 只有「对方没有独立记载」时才按别名桶合并；否则只记冲突，等人工白名单确认。
        owner_id = pool[members[0]].get("id")
        target_id = pool[target].get("id")
        if not looks_like_alias_bucket(pool[target], pool[members[0]].get("name")):
            allowed = any(
                (pair[0] in (owner_id, target_id) and pair[1] in (owner_id, target_id))
                for pair in merge_pairs)
            if not allowed:
                alias_conflicts.append({
                    "alias": normalized,
                    "owner_id": owner_id,
                    "owner_name": pool[members[0]].get("name"),
                    "owner_first_ch": pool[members[0]].get("first_ch"),
                    "target_id": target_id,
                    "target_name": pool[target].get("name"),
                    "target_first_ch": pool[target].get("first_ch"),
                })
                continue
        if union_find.union(members[0], target, allow_cooccur=True):
            alias_merges.append({
                "alias": normalized,
                "merged_name": pool[members[0]].get("name"),
                "merged_id": pool[members[0]].get("id"),
                "target_name": pool[target].get("name"),
                "target_id": pool[target].get("id"),
            })
            merged_alias += 1
    return merged_alias, alias_merges, alias_conflicts


def split_failures(union_find, raw_split):
    """拆分黑名单的最终复查。

    黑名单拦不住构建阶段的同名合并，也可能被间接路径绕开。这里按最终分簇
    复查一遍：还在一起就明确报出来。

    入参是人工结论里原始的单向写法，不是双向表——否则同一对会被从两头各查一次。
    """
    failed = []
    pool = union_find.pool
    for one, others in (raw_split or {}).items():
        left = union_find.id_to_idx.get(one)
        if left is None:
            continue
        for other in others:
            right = union_find.id_to_idx.get(other)
            if right is None or union_find.find(left) != union_find.find(right):
                continue
            same_name = norm(pool[left].get("name")) == norm(pool[right].get("name"))
            failed.append({
                "pair": [one, other],
                "name": pool[left].get("name"),
                "reason": "same_name" if same_name else "indirect_merge",
            })
    return failed
