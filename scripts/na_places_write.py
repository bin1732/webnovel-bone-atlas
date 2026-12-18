"""把可推导的层级写回两处：档案供本轮使用，覆盖文件供下次合并重建。

覆盖文件里已有的条目是人工结论，一律不动——人工大过脚本。
"""

from __future__ import annotations

from novel_atlas.core.store import write_atlas
from novel_atlas.merge.places import (
    PLACE_FIELDS,
    add_place_overrides,
    read_place_overrides,
    write_place_overrides,
)


def write_back(book, data, filled) -> tuple:
    """写回推导结果，返回 ``(档案目录, 写入条数)``。"""
    additions = []
    for place, got, _why, _ok in filled:
        entry = {"id": place.get("id")}
        for key in PLACE_FIELDS:
            if key in got:
                entry[key] = got[key]
            elif key in place:
                entry[key] = place[key]
        additions.append(entry)
    merged = add_place_overrides(read_place_overrides(book), additions)
    write_place_overrides(book, merged)
    target = write_atlas(book, data)
    return target, len(additions)
