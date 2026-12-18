"""境界校验：读档案，检查族、首现与战力时间线。

分级体检：错误只留「下游会崩」的，语义问题一律警告。
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from novel_atlas.core.book import emit_json
from novel_atlas.core.diagnostics import LEVEL_ERROR, LEVEL_WARNING, Report
from novel_atlas.core.store import AtlasStore, manifest_path
from novel_atlas.realms.frames import QUOTE_RE, SCHEMA_VERSION
from novel_atlas.realms.scan import load_chapters

MAX_QUOTE_PROBE = 40
MAX_ERROR_ROWS = 20
MAX_WARNING_ROWS = 10


def chapters_text(book):
    root = Path(book)
    if not (root / "chapters").is_dir():
        return None
    return "\n".join(text for _, text in load_chapters(root))


def check(book, spec_path, as_json=False):
    """分级校验体系文件。"""
    spec_path = Path(spec_path)
    if not spec_path.is_file():
        message = (f"找不到体系文件：{spec_path}\n"
                   "  这本书可能没有境界体系（都市 / 悬疑 / 短篇常见）；"
                   "先跑 realms.py --book <书目录> write。")
        if as_json:
            emit_json("realms check", book, 1, spec=str(spec_path), realms=0,
                      checked_data=False, errors=[message], warnings=[])
            return 1
        raise SystemExit(message)

    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    if spec.get("schema_version") != SCHEMA_VERSION:
        message = (f"{spec_path} 是旧格式（schema_version={spec.get('schema_version')}）\n"
                   "  v3 不再读旧结构，先跑迁移：\n"
                   f"  python \"<SKILL_DIR>/scripts/migrate_realms.py\" --book \"{book}\"")
        if as_json:
            emit_json("realms check", book, 1, spec=str(spec_path), realms=0,
                      checked_data=False, errors=[message], warnings=[])
            return 1
        raise SystemExit(message)

    report = Report()
    families = spec.get("families") or []
    realms = spec.get("realms") or []
    family_ids = [family.get("id") for family in families]
    if len(family_ids) != len(set(family_ids)) or not all(family_ids):
        report.err("family.id", "families[].id 有重复或缺失")
    family_set = set(family_ids)

    seen_ids, seen_name, seen_position = set(), set(), {}
    for realm in realms:
        realm_id = realm.get("id")
        if not realm_id:
            report.err("realm.id.missing", data={"name": realm.get("name")})
            continue
        if realm_id in seen_ids:
            report.err("realm.id.dup", data={"realm": realm_id})
        seen_ids.add(realm_id)
        if realm.get("family") not in family_set:
            report.err("realm.family.dangling",
                       data={"realm": realm_id, "family": realm.get("family")})
        position = (realm.get("family"), realm.get("path") or "", realm.get("rank"))
        if position in seen_position:
            report.err("realm.rank.dup", f"{position} 已被 {seen_position[position]} 占用",
                       data={"realm": realm_id})
        seen_position.setdefault(position, realm_id)
        named = (realm.get("family"), realm.get("name"))
        if named in seen_name:
            report.err("realm.name.dup", f"同族同名：{realm.get('name')}",
                       data={"realm": realm_id})
        seen_name.add(named)
        if not isinstance(realm.get("rank"), int):
            report.err("realm.rank.invalid", f"rank 必须是整数：{realm.get('rank')!r}",
                       data={"realm": realm_id})
        evidence = realm.get("evidence") or {}
        coordinate = (evidence.get("coordinate") or "") if isinstance(evidence, dict) \
            else str(evidence or "")
        if coordinate and not QUOTE_RE.match(coordinate):
            report.err("evidence.coordinate",
                       data={"realm": realm_id, "coordinate": coordinate,
                             "expected": "chN 或 chN:pM"})
        for conflict in realm.get("conflicts") or []:
            report.warn("conflict.open", f"与 {conflict.get('with')} 的证据冲突未解",
                        data={"realm": realm_id})

    # 引文必须真的能在原文搜到——这是「错误可反驳」的地基
    text = chapters_text(book)
    if text is not None:
        compact = re.sub(r"\s+", "", text)
        for realm in realms:
            evidence = realm.get("evidence") or {}
            quote = (evidence.get("quote") or "").strip() if isinstance(evidence, dict) else ""
            if quote and re.sub(r"\s+", "", quote)[:MAX_QUOTE_PROBE] not in compact:
                report.err("evidence.not_found",
                           data={"realm": realm.get("id"), "name": realm.get("name"),
                                 "quote": quote[:MAX_QUOTE_PROBE],
                                 "expected": "引文可在原文检索到", "actual": "未命中"})
            if realm.get("name") and realm["name"] not in text:
                report.warn("realm.name.absent", f"名字未在原文出现：{realm['name']}",
                            data={"realm": realm.get("id")})

    # 战力时间线：引用存在、小阶段匹配、章号不回退、同族跌境。
    # 有档案时以数据里的时间线为准（那才是下游真正会读到的）；
    # 否则退回体系文件里那份（迁移完、还没合并的中间态）。
    index = {realm["id"]: realm for realm in realms if realm.get("id")}
    checked_data = manifest_path(book).is_file()
    if checked_data:
        entities = AtlasStore(book, needs=("entities",)).data.get("entities") or []
        timelines = {entity["id"]: (entity.get("power_history") or []) for entity in entities}
    else:
        timelines = spec.get("power_history") or {}

    for entity_id, timeline in timelines.items():
        previous = None
        for point in timeline or []:
            realm_id = point.get("realm")
            realm = index.get(realm_id)
            if realm is None:
                report.err("power_history.realm", f"境界 {realm_id} 不在体系中",
                           data={"entity": entity_id})
                continue
            stages = realm.get("stages") or []
            if point.get("stage") and stages and point["stage"] not in stages:
                report.err("power_history.stage", f"小阶段 {point['stage']} 不属于 {realm_id}",
                           data={"entity": entity_id})
            if not realm.get("verified"):
                report.warn("power_history.provisional", f"引用了未核实的境界 {realm_id}",
                            data={"entity": entity_id})
            if previous is not None:
                earlier = index.get(previous.get("realm"))
                if isinstance(point.get("ch"), int) and isinstance(previous.get("ch"), int) \
                        and point["ch"] < previous["ch"]:
                    report.err("power_history.order",
                               f"ch{point['ch']} 章号回退（上一条是 ch{previous['ch']}）",
                               data={"entity": entity_id})
                # 同章的多条没有先后，不比高低
                if earlier and point["ch"] != previous.get("ch") \
                        and realm.get("family") == earlier.get("family") \
                        and realm.get("rank", 0) < earlier.get("rank", 0):
                    report.warn("power_history.regress",
                                f"由 {earlier['name']} 降到 {realm['name']}（跌境？）",
                                data={"entity": entity_id})
            previous = point

    pending = sum(1 for realm in realms if not realm.get("verified"))
    info = {"realms": len(realms), "families": len(families),
            "excluded": len(spec.get("excluded") or []),
            "pending": pending,
            "conflicts": sum(len(realm.get("conflicts") or []) for realm in realms)}
    errors = report.dicts(LEVEL_ERROR)
    warnings = report.dicts(LEVEL_WARNING)
    code = 0 if not errors else 1

    if as_json:
        emit_json("realms check", book, code, spec=str(spec_path),
                  checked_data=checked_data, errors=errors, warnings=warnings, **info)
        return code
    print(f"校验体系 {spec_path}：{info['families']} 个可比域 · {info['realms']} 级"
          f" · {pending} 条待确认 · {info['conflicts']} 条冲突"
          + ("" if checked_data else "（书目录里还没有 atlas/，只校验体系文件）"))
    if errors:
        print(f"\n错误（{len(errors)} 条，会阻塞 build）：")
        for item in errors[:MAX_ERROR_ROWS]:
            print("  ✗ " + json.dumps(item, ensure_ascii=False))
    if warnings:
        print(f"\n警告（{len(warnings)} 条，不阻塞）：")
        for item in warnings[:MAX_WARNING_ROWS]:
            print("  ! " + json.dumps(item, ensure_ascii=False))
    if not errors and not warnings:
        print("无问题")
    return code
