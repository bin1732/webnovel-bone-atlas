"""地点层级推导：按结构与名称类型定 ``level`` / ``branch``，拿不准的不猜。

规则出处是地点分类文档：``level`` 表示地理类型，不是父级深度。名称能看出类型时
直接用名称类型（允许跨级：城池可以直接挂大陆）；名称没有类型词时才退回
「父级 + 1」做保守推导。给地点硬凑一个根，比留空更糟。
"""

from __future__ import annotations

from novel_atlas.places.taxonomy import type_branch, type_level

# 地点属性里可能写着所属势力的键，按可信度排序
OWNER_KEYS = ("所属势力", "门派", "势力", "所属")
# 势力实体属性里可能写着驻地的键
SEAT_KEYS = ("驻地", "山门", "宗门", "所在地")


def owner_name(place: dict) -> str:
    """地点属性里的所属势力名。"""
    attrs = place.get("attrs") or {}
    for key in OWNER_KEYS:
        value = attrs.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def owner_seat(place: dict, by_id: dict, entities) -> tuple[str, str]:
    """按所属势力的驻地找地理父级。

    势力可以同时是地点：宗门占据的山门、山谷本身就在地点表里。这里不把实体标识
    写进 ``parent``（父级只能写地点标识），而是找到该势力属性里的驻地对应的地点，
    再把父级指过去；找不到或重名时返回空，交人工判定。
    """
    owner = owner_name(place)
    if not owner:
        return "", ""
    org = next((item for item in (entities or [])
                if item.get("type") == "org" and item.get("name") == owner), None)
    if not org:
        return "", ""
    attrs = org.get("attrs") or {}
    seat = ""
    for key in SEAT_KEYS:
        value = attrs.get(key)
        if isinstance(value, str) and value.strip():
            seat = value.strip()
            break
    if not seat:
        return "", ""
    matched = [item for item in by_id.values() if item.get("name") == seat]
    if len(matched) != 1 or matched[0].get("id") == place.get("id"):
        return "", ""
    return matched[0]["id"], f"所属势力 {owner} 的驻地「{seat}」"


def derive(place: dict, by_id: dict, entities=None) -> tuple[dict, str]:
    """返回 ``({level, branch}, 依据)``；拿不准的字段不放进结果。"""
    name = place.get("name") or ""
    parent_id = place.get("parent") or ""
    parent = by_id.get(parent_id)
    out: dict = {}
    why: list[str] = []

    if parent_id and parent is None:
        # 断链的父级不能当根节点处理，否则会把错结构包装成合法根。
        return {}, "父级 %s 不存在" % parent_id

    if not parent_id:
        seat_id, seat_why = owner_seat(place, by_id, entities)
        if seat_id:
            parent_id = seat_id
            parent = by_id.get(seat_id)
            out["parent"] = seat_id
            why.append(seat_why + "，回挂为父级")

    if isinstance(place.get("level"), int):
        # 已有层级的一律保留，只补分支：人工判定不该被脚本覆盖。
        out["level"] = place["level"]
        why.append("保留已有 L%d" % place["level"])

    hint = type_level(name)
    if "level" in out:
        pass
    elif parent is None:
        if hint == 4 and not place.get("virtual"):
            # 宗门、洞府、殿阁这类结构不可能是地理根节点：宁可留空等人工补父级，
            # 也不把一间石屋兜底成和大陆并列的根。
            why.append("名称像 L4（宗门/洞府/殿阁）但没有父级，需人工补")
        else:
            out["level"] = 1
            why.append("无父级→L1" + ("（名称像 L%d，疑似缺父级容器，复核）" % hint
                                      if hint and hint > 1 else ""))
    else:
        parent_level = parent.get("level")
        if isinstance(parent_level, int):
            if hint is not None:
                out["level"] = hint
                why.append("名称类型 L%d" % hint + (
                    "（跨级挂在 L%d 下，属合法关系）" % parent_level
                    if hint != parent_level + 1 else ""))
            else:
                out["level"] = min(parent_level + 1, 4)
                why.append("父级 L%d→L%d（名称无类型词，按结构取）"
                           % (parent_level, out["level"]))
        else:
            why.append("父级 %s 自己也缺层级" % parent.get("id"))

    if "branch" not in out:
        named = type_branch(name)
        if parent is not None and parent.get("branch"):
            out["branch"] = parent["branch"]
            why.append("继承父级 %s" % parent["branch"])
        elif named:
            out["branch"] = named
            why.append("名称分支 %s" % named)
        elif parent is None:
            out["branch"] = "continent"
            why.append("根节点默认 continent（低置信）")

    return out, "；".join(why) or "无法推导"


def _needs_parent(place: dict) -> bool:
    """字段齐全但 L2+ 没有父级：也要补，不能只补缺层级与分支的。"""
    level = place.get("level")
    return (isinstance(level, int) and not isinstance(level, bool)
            and level > 1 and not place.get("parent"))


def _complete(place: dict) -> bool:
    return (isinstance(place.get("level"), int) and place.get("branch")
            and not _needs_parent(place))


def plan(places, entities) -> dict:
    """把待补地点反复扫到不再前进：能定的就地写回，定不了的交人工。

    返回 ``todo``（待补地点，顺序稳定）、``rows``（逐条推导结果）、
    ``unknown``（需人工判定）、``filled``（可推导的那部分）。
    """
    by_id = {place.get("id"): place for place in places}
    todo = [place for place in places
            if not (isinstance(place.get("level"), int) and place.get("branch"))
            or _needs_parent(place)]
    rows: list[tuple[dict, dict, str, bool]] = []

    # 父级可能自己也在待补列表里，所以按「能定几个定几个」反复扫，直到不再前进。
    while True:
        progressed = False
        for place in todo:
            if _complete(place):
                continue
            got, why = derive(place, by_id, entities)
            if "level" not in got or not got.get("branch"):
                continue
            if _needs_parent(place) and not got.get("parent"):
                continue
            if not isinstance(place.get("level"), int):
                place["level"] = got["level"]
            place["branch"] = place.get("branch") or got["branch"]
            if got.get("parent") and not place.get("parent"):
                place["parent"] = got["parent"]
            rows.append((place, got, why, True))
            progressed = True
        if not progressed:
            break

    unknown: list[tuple[dict, str]] = []
    for place in todo:
        if _complete(place):
            continue
        got, why = derive(place, by_id, entities)
        rows.append((place, got, why, False))
        unknown.append((place, why))
    filled = [row for row in rows if row[3]]
    return {"todo": todo, "rows": rows, "unknown": unknown, "filled": filled}
