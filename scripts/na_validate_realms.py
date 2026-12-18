"""境界体系：首现章分组、属性修为自洽、可比域结构、战力时间线。"""

from __future__ import annotations


def check_first_ch_groups(data, report):
    """同一章里出现多个境界共享首现章。

    三个以上通常是「本界共分炼气、筑基……」这类体系总述句，不是覆盖错误；
    逐个告警只会刷屏，汇总成一条即可。
    """
    groups = {}
    for realm in data.get("realms") or []:
        first = realm.get("first_ch")
        if not isinstance(first, int):
            continue
        groups.setdefault(first, []).append(str(realm.get("name") or realm.get("id") or ""))
    for first, names in sorted(groups.items()):
        if len(names) < 2:
            continue
        if len(names) >= 3:
            report.warn("字段", f"{len(names)} 个境界同为 first_ch={first}"
                                f"（{'、'.join(names[:4])}…），"
                                "多半是境界体系总述句；若为误填请逐个核对")
        else:
            report.warn("字段", f"境界 {names[1]} 与 {names[0]} "
                                f"同为 first_ch={first}，检查首现章是否被后期信息覆盖")


def check_attrs_realm(data, report):
    """属性里的当前修为应与战力时间线末节点同境。

    属性是全书视角的当前境界，时间线末节点应与它一致；不一致多半是时间线被截断
    （体系文件只分析到早期章段就覆盖了批次节点）。
    """
    realm_names = {realm.get("id"): realm.get("name")
                   for realm in data.get("realms") or [] if realm.get("id")}
    realm_aliases = {realm.get("id"): (realm.get("aliases") or [])
                     for realm in data.get("realms") or [] if realm.get("id")}
    for entity in data.get("entities") or []:
        history = [point for point in (entity.get("power_history") or [])
                   if isinstance(point.get("ch"), int) and point.get("realm")]
        current = ((entity.get("attrs") or {}).get("修为") or "").strip()
        if not history or not current:
            continue
        last = max(history, key=lambda point: point["ch"])
        names = [realm_names.get(last["realm"])] + realm_aliases.get(last["realm"], [])
        names = [name for name in names if name]
        if names and not any(name in current for name in names):
            report.warn("字段", f"实体 {entity.get('id')} 的 attrs.修为={current} 与 "
                                f"power_history 末节点 {names[0]} 不一致，"
                                "检查境界轨迹是否被截断")


def check_families(data, report):
    """境界结构与可比域。"""
    families = data.get("families") or []
    family_ids = [family.get("id") for family in families]
    if len(family_ids) != len(set(family_ids)) or not all(family_ids):
        report.err("规则5", "families[].id 有重复或缺失")
    family_set = set(family_ids)
    occupied = {}
    for realm in data.get("realms") or []:
        family = realm.get("family")
        if family and family not in family_set:
            report.err("规则5", f"境界 {realm.get('name')} 的 family {family} 不存在")
        if not isinstance(realm.get("rank"), int):
            report.err("规则5", f"境界 {realm.get('name')} 的 rank 必须是整数："
                                f"{realm.get('rank')!r}")
            continue
        # （可比域, 路径, 层次）唯一；层次不要求连续——边定不出的先后就是并列。
        key = (family, realm.get("path") or "", realm["rank"])
        if key in occupied:
            report.err("规则5", f"{key} 被 {occupied[key]} 与 {realm.get('id')} 同时占用")
        occupied.setdefault(key, realm.get("id"))
        if realm.get("kind", "realm") not in ("realm", "technique_tier"):
            report.err("规则5", f"境界 {realm.get('name')} 的 kind 越界：{realm.get('kind')}")
    for family in families:
        if (family.get("power_kind")
                and family["power_kind"] not in ("realm", "external", "technique_tier")):
            report.err("规则5", f"可比域 {family.get('name')} 的 power_kind 越界："
                                f"{family['power_kind']}")


def check_power_timeline(data, report, index):
    """战力时间线：章号回退、体系外境界、小阶段归属与跌境。

    时间线按（章号, 境界, 小阶段）去重：同章允许有多条，换了境界或小阶段就是两条事实。
    这里只拦章号回退；同章的相邻两条没有先后，不比高低。
    """
    realms = index.realm
    stages = {identifier: set(realm.get("stages") or [])
              for identifier, realm in realms.items()}
    for entity in data.get("entities") or []:
        history = entity.get("power_history") or []
        for position, point in enumerate(history):
            if not isinstance(point.get("ch"), int):
                report.err("规则6", f"{entity.get('name')} power_history 缺少章号：{point}")
                continue
            if point.get("realm") not in realms:
                report.err("规则6", f"{entity.get('name')} 的境界 {point.get('realm')} 不在体系中"
                                    "（抽取时发现的体系外境界由 merge 收进 realms.pending.json，"
                                    "重跑 merge 即可）")
            elif (point.get("stage") and stages[point["realm"]]
                  and point["stage"] not in stages[point["realm"]]):
                report.err("规则6", f"{entity.get('name')} 的小阶段 {point['stage']} "
                                    f"不属于 {point['realm']}")
            previous = history[position - 1] if position else None
            if previous and isinstance(previous.get("ch"), int) and point["ch"] < previous["ch"]:
                report.err("规则6", f"{entity.get('name')} power_history 章号回退"
                                    f"（ch{point['ch']} 排在 ch{previous['ch']} 之后）")
            if (previous and point.get("realm") in realms
                    and previous.get("realm") in realms
                    and point["ch"] != previous.get("ch")):
                before, after = realms[previous["realm"]], realms[point["realm"]]
                # 只有同一可比域内才谈得上跌境；跨域不可比，比了就是错。
                if (before.get("family") == after.get("family")
                        and after.get("rank", 0) < before.get("rank", 0)):
                    report.warn("跌境", f"{entity.get('name')} 在 ch{point['ch']} 由 "
                                        f"{before.get('name')} 降到 {after.get('name')}")
