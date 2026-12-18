"""校验各域共用的数值判断与索引。

``num`` 排除布尔：布尔是整数的子类，``isinstance(True, int)`` 为真，
不排除的话「权重 = True」会被当成合法数值。索引是校验过程中反复查的四张表，
建一次传下去，避免每个校验域各自再写一遍。
"""

from __future__ import annotations

from dataclasses import dataclass


def num(value):
    """是数字且不是布尔。"""
    return isinstance(value, (int, float)) and not isinstance(value, bool)


@dataclass(frozen=True)
class AtlasIndex:
    """按标识索引的四张表，外加「标识 → 所属集合」的全局唯一表。"""

    ids: dict
    ent: dict
    place: dict
    realm: dict
    fs: dict


def build_index(data, ids) -> AtlasIndex:
    return AtlasIndex(
        ids=ids,
        ent={item.get("id"): item for item in data.get("entities") or []},
        place={item.get("id"): item for item in data.get("places") or []},
        realm={item.get("id"): item for item in data.get("realms") or []},
        fs={item.get("id"): item for item in data.get("foreshadows") or []},
    )
