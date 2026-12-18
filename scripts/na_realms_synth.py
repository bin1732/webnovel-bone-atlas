"""权威文件合成：扫描层 + 人工层 + 待处理清单 → 权威体系文件。"""

from __future__ import annotations

import hashlib

from novel_atlas.merge.realms import PENDING_FILE
from novel_atlas.realms.frames import SCHEMA_VERSION

DEFAULT_FAMILY_NAME = "默认"


def realm_id(name):
    """标识符不透明、与层次解耦；改名即新条目（改名请改用别名）。

    8 位十六进制：单本两千级境界的碰撞概率很低，真撞了由合成阶段的后缀兜底，
    不指望概率本身够小。
    """
    return "r_" + hashlib.sha1(name.encode("utf-8")).hexdigest()[:8]


def index_overrides(overrides):
    """人工层以名字为键；别名也建索引。"""
    by_name, by_family = {}, {}
    for item in (overrides or {}).get("realms") or []:
        for key in [item.get("name"), *(item.get("aliases") or [])]:
            if key:
                by_name.setdefault(key, item)
    for item in (overrides or {}).get("families") or []:
        if item.get("name"):
            by_family[item["name"]] = item
    return by_name, by_family


def pending_adds(items):
    """清单里标为「是境界」的条目，转成与人工层新增相同的形状。

    分批抽取时才发现、扫描里没有的境界：复核后在清单里写下族与层次，
    这里把它们当成人已确认的条目并入。没写层次的没法定位，直接指出是哪一条。
    """
    out = []
    for item in items or []:
        if item.get("status") != "realm" or not item.get("name"):
            continue
        rank = item.get("rank")
        if not isinstance(rank, int) or isinstance(rank, bool):
            raise SystemExit(f"{PENDING_FILE}：「{item['name']}」标为 realm，但没写 rank"
                             "（族内层次的整数）。补上后重跑 synthesize")
        chapters = [seen.get("ch") for seen in item.get("seen") or []
                    if isinstance(seen.get("ch"), int)]
        out.append({"name": item["name"], "action": "add",
                    "family": item.get("family") or DEFAULT_FAMILY_NAME, "rank": rank,
                    "stages": list(item.get("stages") or []),
                    "first_ch": min(chapters) if chapters else None,
                    "evidence": {"coordinate": f"ch{min(chapters)}"} if chapters else {},
                    "origin": "manual", "verified": False})
    return out


def synthesize(scan, overrides, pending=None):
    """权威 = 扫描层全量 − 排除 + 人工层新增 + 清单里确认的境界 + 人工层覆盖。"""
    overrides = overrides or {}
    by_name, by_family = index_overrides(overrides)
    # 同名条目以人工层为准：它是更明确的结论
    for patch in pending_adds(pending):
        by_name.setdefault(patch["name"], patch)
    out_families, family_by_name = [], {}
    id_owner = {}

    def alloc_id(name, preferred=None):
        """同一个名字永远得到同一个标识符；两个不同名字撞上时加后缀。"""
        base = preferred or realm_id(name)
        candidate, suffix = base, 2
        while candidate in id_owner and id_owner[candidate] != name:
            candidate = f"{base}_{suffix}"
            suffix += 1
        id_owner[candidate] = name
        return candidate

    def ensure_family(name, patch=None, first_ch=None, evidence=None, kind=None):
        family = family_by_name.get(name)
        if family is None:
            family = {"id": f"fam_{len(out_families) + 1:02d}", "name": name,
                      "power_kind": (patch or {}).get("power_kind") or kind or "realm",
                      "first_ch": first_ch,
                      "desc": (patch or {}).get("desc", ""),
                      "verified": bool((patch or {}).get("verified", False)),
                      "evidence": evidence}
            out_families.append(family)
            family_by_name[name] = family
        return family

    for family in scan.get("families") or []:
        patch = by_family.get(family["name"])
        ensured = ensure_family(family["name"], patch, family.get("first_ch"),
                                family.get("evidence"), family.get("power_kind"))
        if patch:
            if patch.get("power_kind"):
                ensured["power_kind"] = patch["power_kind"]
            if patch.get("desc"):
                ensured["desc"] = patch["desc"]
            if "verified" in patch:
                ensured["verified"] = bool(patch["verified"])
    for name, patch in by_family.items():
        if patch.get("action") == "add" and name not in family_by_name:
            ensure_family(name, patch)

    out_realms, seen = [], set()
    for realm in scan.get("realms") or []:
        patch = by_name.get(realm["name"])
        if patch and patch.get("action") == "exclude":
            continue
        family_name = (patch or {}).get("family") or realm["family_name"]
        family = ensure_family(family_name, by_family.get(family_name))
        out_realms.append({
            "id": alloc_id(realm["name"], (patch or {}).get("id")),
            "family": family["id"],
            "path": (patch or {}).get("path", realm.get("path")),
            "name": realm["name"],
            "rank": int((patch or {}).get("rank", realm["rank"])),
            "stages": list((patch or {}).get("stages", realm.get("stages") or [])),
            "first_ch": realm.get("first_ch"),
            "desc": (patch or {}).get("desc", realm.get("desc", "")),
            "aliases": list((patch or {}).get("aliases", realm.get("aliases") or [])),
            "origin": realm["origin"],
            "confidence": realm["confidence"],
            "verified": bool((patch or {}).get("verified", realm.get("verified", False))),
            "conflicts": realm.get("conflicts") or [],
            "evidence": realm.get("evidence") or {},
        })
        seen.add(realm["name"])

    # 人工层新增：扫描没提到、但人已确认存在的境界
    for name, patch in by_name.items():
        if patch.get("action") not in ("add", "accept") or name in seen:
            continue
        family_name = patch.get("family") or DEFAULT_FAMILY_NAME
        family = ensure_family(family_name, by_family.get(family_name))
        out_realms.append({
            "id": alloc_id(name, patch.get("id")), "family": family["id"],
            "path": patch.get("path"), "name": patch.get("name") or name,
            "rank": int(patch.get("rank", 1)),
            "stages": list(patch.get("stages") or []),
            "first_ch": patch.get("first_ch"), "desc": patch.get("desc", ""),
            "aliases": list(patch.get("aliases") or []),
            "origin": patch.get("origin") or ("migrated" if patch["action"] == "accept"
                                              else "manual"),
            "confidence": 1.0,
            "verified": bool(patch.get("verified", True)),
            "conflicts": [], "evidence": patch.get("evidence") or {},
        })
        seen.add(name)

    excluded, seen_excluded = [], set()
    for item in (scan.get("excluded") or []) + (overrides.get("excluded") or []):
        patch = by_name.get(item["name"])
        if patch and patch.get("action") == "accept":
            continue
        if item["name"] in seen_excluded:
            continue
        seen_excluded.add(item["name"])
        excluded.append({"name": item["name"], "kind": item.get("kind", "noise"),
                         "reason": item.get("reason", ""),
                         "origin": item.get("origin", "suffix"),
                         "evidence": item.get("evidence") or {}})

    # 空族不写；族标识重排保持连续
    used = {realm["family"] for realm in out_realms}
    out_families = [family for family in out_families if family["id"] in used]
    remap = {family["id"]: f"fam_{index:02d}" for index, family in enumerate(out_families, 1)}
    for family in out_families:
        family["id"] = remap[family["id"]]
    for realm in out_realms:
        realm["family"] = remap[realm["family"]]
    out_realms.sort(key=lambda realm: (realm["family"], realm["rank"], realm["name"]))

    return {
        "schema_version": SCHEMA_VERSION,
        "meta": scan.get("meta") or {},
        "families": out_families,
        "realms": out_realms,
        "excluded": excluded,
        "power_history": overrides.get("power_history") or {},
    }
