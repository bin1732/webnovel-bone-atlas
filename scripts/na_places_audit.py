"""地点树审计：根节点、结构问题与简介里的地点线索。

脚本只对事实性的结构错误负责；「简介里提到别的地点、要不要改父级」属于地理判断，
摊开给上层流程回原文确认。
"""

from __future__ import annotations

from novel_atlas.core.diagnostics import (
    LEVEL_ERROR,
    LEVEL_INFO,
    LEVEL_WARNING,
    Report,
)
from novel_atlas.places.taxonomy import type_level

# 简介里出现另一个地点名时，用相邻词判断它是在说「包含」还是「相邻/方向」。
# 只把同级或更上位的「包含」语气列成较可能线索，邻近与方向另列参考。
CONTAIN_AFTER = (
    "内", "中", "里", "上", "下", "边缘", "境内", "地界", "深处", "腹内",
    "山顶", "山腹", "谷内", "城中", "城内", "城外", "村中", "岛上",
    "岛西", "岛东", "山脚", "峰顶", "峰腰", "外围", "旁", "侧",
)
NEIGHBOR_AFTER = (
    "交界", "相邻", "紧邻", "靠近", "边界", "入口", "外", "附近", "相隔",
    "对面", "西", "东", "南", "北",
)
NEIGHBOR_BEFORE = ("通往", "通向", "连接")
CONTAIN_BEFORE = ("位于", "地处", "在", "属于", "归属", "进入",
                  "深入", "抵达", "来到")

# 这些名字在简介里经常是普通名词（「石屋内分设单间」），不是特指某个地点。
GENERIC_PLACE_NAMES = {
    "石屋", "石室", "药园", "大殿", "洞府", "密室", "阁楼", "茶馆",
    "客栈", "坊市", "山谷", "山脉", "小岛", "荒岛", "村落", "森林", "沼泽",
}

WINDOW = 6


def _tone(desc: str, start: int, name: str) -> str:
    """按名字前后的相邻词判断这次提及的语气。"""
    tail = desc[start + len(name):start + len(name) + WINDOW]
    head = desc[max(0, start - WINDOW):start]
    if any(tail.startswith(word) for word in NEIGHBOR_AFTER):
        return "邻近"
    if any(head.endswith(word) for word in NEIGHBOR_BEFORE):
        return "邻近"
    if any(tail.startswith(word) for word in CONTAIN_AFTER):
        return "包含"
    if any(head.endswith(word) for word in CONTAIN_BEFORE):
        return "包含"
    return "其他"


def _ancestors(place: dict, by_id: dict) -> set:
    out: set = set()
    current = place.get("parent")
    seen: set = set()
    while current and current in by_id and current not in seen:
        seen.add(current)
        out.add(current)
        current = by_id[current].get("parent")
    return out


def _desc_mentions(place: dict, names: list[dict]) -> list[dict]:
    """按最长地名优先扫简介，避免「某山」被「某山脉」抢先匹配。"""
    desc = place.get("desc") or ""
    hits: list[dict] = []
    used: list[tuple[int, int]] = []
    for other in names:
        if other.get("id") == place.get("id") or other.get("name") in GENERIC_PLACE_NAMES:
            continue
        start = 0
        while True:
            index = desc.find(other["name"], start)
            if index < 0:
                break
            end = index + len(other["name"])
            if any(low <= index < high or low < end <= high for low, high in used):
                start = index + 1
                continue
            used.append((index, end))
            hits.append({
                "id": other.get("id"),
                "name": other.get("name"),
                "level": other.get("level"),
                "kind": _tone(desc, index, other["name"]),
                "snippet": desc[max(0, index - 16):end + 20],
            })
            start = end
    return hits


def audit_places(data: dict) -> dict:
    """只读审计：树结构加简介里的父级线索。"""
    places = data.get("places") or []
    by_id = {place.get("id"): place for place in places}
    names = sorted((place for place in places if len(place.get("name") or "") >= 2),
                   key=lambda place: len(place["name"]), reverse=True)
    roots = [place for place in places if not place.get("parent")]
    # 结构问题、较可能线索、邻接参考分别对应错误、警告、提示三级，
    # 只有一处定义，返回时再按级别还原成三栏。
    report = Report()

    for place in places:
        level, branch = place.get("level"), place.get("branch")
        parent = by_id.get(place.get("parent")) if place.get("parent") else None
        if place.get("parent") and parent is None:
            report.err("断链", f"parent={place['parent']} 不存在",
                       data={"place": place.get("name")})
            continue
        if not isinstance(level, int) or isinstance(level, bool) or level not in (1, 2, 3, 4):
            report.err("缺层级", f"level={level!r}", data={"place": place.get("name")})
            continue
        if level == 1 and place.get("parent"):
            report.err("L1有父级", place["parent"], data={"place": place.get("name")})
        if level > 1 and not place.get("parent"):
            report.err("缺父级", f"L{level} 没有 parent", data={"place": place.get("name")})
        if (level == 1 and not place.get("parent") and branch == "continent"
                and not place.get("virtual")
                and type_level(place.get("name") or "") == 4):
            report.err("L1结构", "宗门/洞府/殿阁不能当地理根节点",
                       data={"place": place.get("name")})
        if parent:
            parent_level = parent.get("level")
            if isinstance(parent_level, int) and level < parent_level:
                # 子级类型低于父级：多半是类型标反，但不阻断（分类允许跨级）。
                report.warn("层级倒挂",
                            f"L{level} 低于父级 {parent.get('name')} L{parent_level}，"
                            "检查是否标反（不阻断）",
                            data={"place": place.get("name")})
            if branch and parent.get("branch") and branch != parent["branch"]:
                report.err("分支不一致", f"{branch} / 父级 {parent.get('branch')}",
                           data={"place": place.get("name")})
            parent_first, first = parent.get("first_ch"), place.get("first_ch")
            if (isinstance(parent_first, int) and isinstance(first, int)
                    and parent_first > first):
                report.warn("首现倒挂",
                            f"ch{first} 早于父级 {parent.get('name')} ch{parent_first}",
                            data={"place": place.get("name")})

        # 简介线索只是证据：把简介里出现的其他地点、语气与当前父级一起列出来，
        # 由上层回原文判断要不要改父级。脚本不自动定父级。
        ancestors = _ancestors(place, by_id)
        current = parent.get("name") if parent else ""
        for hit in _desc_mentions(place, names):
            if hit["kind"] == "其他" or hit["id"] in ancestors or hit["name"] == current:
                continue
            hit_level = hit["level"]
            # 只列同级或更上位的地点；更下位的多半是简介在描述子地点。
            if (isinstance(hit_level, int) and isinstance(level, int)
                    and hit_level > level):
                continue
            detail = (f"当前父级 {current or '—'}；简介提到 {hit['name']}"
                      f"(L{hit_level if hit_level is not None else '?'}，{hit['kind']})："
                      f"「{hit['snippet']}」")
            if hit["kind"] == "包含":
                report.warn("简介线索", detail, data={"place": place.get("name")})
            else:
                report.info("简介线索", detail, data={"place": place.get("name")})

    # 重名只提示，不直接判错：同名地点在不同地域是允许的。
    seen: dict = {}
    for place in places:
        seen.setdefault(place.get("name"), []).append(place.get("id"))
    for name, ids in seen.items():
        if name and len(ids) > 1:
            report.warn("重名", "、".join(ids), data={"place": name})

    return {
        "total": len(places),
        "roots": [{"id": place.get("id"), "name": place.get("name"),
                   "level": place.get("level")} for place in roots],
        "issues": report.audit_rows(LEVEL_ERROR),
        "hints": report.audit_rows(LEVEL_WARNING),
        "neighbors": report.audit_rows(LEVEL_INFO),
    }


def structure_issues(places) -> tuple[list[dict], list[dict]]:
    """字段齐全但结构非法的地点，以及语义荒唐的根。

    返回 ``(broken, root_suspects)``：前者是 L2+ 没有父级（校验会拒绝整份数据），
    后者是名字类型为 L4 却挂在根上（结构合法但语义错，校验拦不住）。
    """
    broken = [place for place in places
              if isinstance(place.get("level"), int)
              and not isinstance(place.get("level"), bool)
              and place["level"] > 1 and not place.get("parent")]
    root_suspects = [place for place in places
                     if place.get("level") == 1 and not place.get("parent")
                     and not place.get("virtual")
                     and type_level(place.get("name") or "") == 4]
    return broken, root_suspects
