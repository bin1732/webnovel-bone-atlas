"""实体引用索引：字面标识、派生标识、唯一正名与歧义正名只在这里解析。

批次校验、合并前复查与合并阶段的端点重映射共用这一份口径。「哪个字段允许
哪种引用」也在这里声明：范围（本批 / 本批加目录）与允许的写法（标识 / 派生标识 /
正名）各只有一处定义。别名一律不在允许写法里——它可以合并，但不能当引用写进批次。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from novel_atlas.core.names import GENERIC_NAME_RE, entity_id, norm

# 实体引用的三种写法
ENTITY_FORMS = frozenset({"id", "derived", "name"})


@dataclass(frozen=True)
class RefSpec:
    """一个引用字段的契约。

    - ``scope``：``local`` 只在本批解析；``catalog`` 本批加上已落地目录；
    - ``forms``：允许的写法；
    - ``field``：展示名，文档从这里渲染；
    - ``note``：给文档的一句话说明。
    """

    scope: str
    forms: frozenset
    field: str
    note: str = ""


REFERENCES: dict[str, RefSpec] = {
    "relations.s": RefSpec("catalog", ENTITY_FORMS, "relations[].s"),
    "relations.t": RefSpec("catalog", ENTITY_FORMS, "relations[].t"),
    "chapters.battles.a": RefSpec("catalog", ENTITY_FORMS, "chapters[].battles[].a",
                                  "参战方必须是人物"),
    "chapters.battles.b": RefSpec("catalog", ENTITY_FORMS, "chapters[].battles[].b",
                                  "参战方必须是人物"),
    "chapters.new_entities": RefSpec("local", ENTITY_FORMS, "chapters[].new_entities",
                                     "本批首次登场；跨批的已在前面批次登记过"),
    "chapters.new_foreshadows": RefSpec("local", frozenset({"id"}),
                                        "chapters[].new_foreshadows",
                                        "本批伏笔，只认显式 id（不派生）；"
                                        "合并时按归并结果改写为最终 id"),
}


def spec_for(path):
    """引用字段的契约；未登记返回 ``None``（调用方不许静默按默认范围放行）。"""
    return REFERENCES.get(path)


def resolve_value(index, path, value):
    """按字段契约解析引用；未登记的路径抛 ``KeyError``（开发期错误，不是数据错误）。"""
    return index.ref(value, REFERENCES[path].forms)


@dataclass
class EntityIndex:
    """可解析引用的集合。

    - ``ids``：字面标识（含地点、概念等非实体标识）；
    - ``derived_ids``：留空标识的实体按名字加类型派生的标识；
    - ``types``：实体标识 → 类型，只有实体有条目；
    - ``name_ids``：唯一正名 → 实体标识，同名多类型时不收；
    - ``ambiguous``：同名多类型的正名，只能给提示，不能猜；
    - ``renames``：合并阶段的旧标识 → 最终标识，批次阶段为空。
    """

    ids: set = field(default_factory=set)
    derived_ids: set = field(default_factory=set)
    types: dict = field(default_factory=dict)
    name_ids: dict = field(default_factory=dict)
    ambiguous: set = field(default_factory=set)
    renames: dict = field(default_factory=dict)

    @classmethod
    def from_batches(cls, batches):
        """汇总批次里可引用的实体，口径与合并阶段的批次读取一致。

        留空标识的实体按名字加类型派生（引用端算不出摘要，只能查表）；
        同名同类型会被合并成一条，按排序取一个代表标识；同名不同类型无法判断指谁，
        进歧义集合。「姓氏加氏」是特例：只有同名分属多个阵营时才判为歧义。
        """
        ids, derived, types = set(), set(), {}
        name_types, name_ids, name_groups = {}, {}, {}
        for _, batch in batches:
            if not isinstance(batch, dict):
                continue
            for key in ("entities", "places", "concepts", "foreshadows", "volumes"):
                for item in batch.get(key) or []:
                    if not isinstance(item, dict):
                        continue
                    ident = item.get("id")
                    if ident:
                        ident = str(ident)
                        ids.add(ident)
                    elif key == "entities":
                        ident = entity_id(item.get("name"), item.get("type"))
                        derived.add(ident)
                    else:
                        continue
                    if key != "entities":
                        continue
                    types[ident] = item.get("type")
                    name_key = norm(item.get("name") or "")
                    if name_key:
                        name_types.setdefault(name_key, set()).add(item.get("type"))
                        name_ids.setdefault(name_key, set()).add(ident)
                        name_groups.setdefault(name_key, set()).add(item.get("group") or "")
        split_generic = {name_key for name_key, groups in name_groups.items()
                         if GENERIC_NAME_RE.match(name_key) and len(groups) > 1}
        return cls(
            ids=ids,
            derived_ids=derived,
            types=types,
            name_ids={name_key: sorted(hits)[0] for name_key, hits in name_ids.items()
                      if len(name_types[name_key]) == 1 and name_key not in split_generic},
            ambiguous={name_key for name_key, kinds in name_types.items() if len(kinds) > 1}
                      | split_generic,
        )

    @classmethod
    def from_name_map(cls, id_map, name_map):
        """合并阶段：旧标识或最终标识 → 最终标识；正名值为空的是歧义。"""
        id_map = id_map or {}
        name_map = name_map or {}
        return cls(
            ids=set(id_map),
            name_ids={name_key: final for name_key, final in name_map.items() if final},
            ambiguous={name_key for name_key, final in name_map.items() if not final},
            renames=dict(id_map),
        )

    def merged(self, other):
        """叠加另一个索引，本索引优先；用于单批校验时把目录并到本批上。"""
        return EntityIndex(
            ids=self.ids | other.ids,
            derived_ids=self.derived_ids | other.derived_ids,
            types={**other.types, **self.types},
            name_ids={**other.name_ids, **self.name_ids},
            ambiguous=self.ambiguous | other.ambiguous,
            renames={**other.renames, **self.renames},
        )

    def ref(self, value, forms=ENTITY_FORMS):
        """按允许的写法解析；不接受的写法返回 ``None``，不猜。"""
        if not isinstance(value, str) or not value:
            return None
        if "id" in forms:
            hit = self.renames.get(value)
            if hit:
                return hit
            if value in self.ids:
                return value
        if "derived" in forms and value in self.derived_ids:
            return self.renames.get(value, value)
        if "name" in forms:
            return self.name_ids.get(norm(value))
        return None

    def resolve(self, value):
        """把引用换成实体标识；空值、歧义与查无此人返回 ``None``，不猜。"""
        return self.ref(value)

    def hint(self, value):
        """歧义正名给一句可操作的提示，否则空串。"""
        if norm(str(value)) in self.ambiguous:
            return ("；该正名在目录里对应多个实体"
                    "（同名不同类型，或泛称分属不同 group），请改写成实体 id")
        return ""
