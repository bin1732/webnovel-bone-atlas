"""旧版体系文件 → 当前版本：只搬结构，不重扫。"""

from __future__ import annotations

import json
import shutil
from datetime import datetime
from pathlib import Path

from novel_atlas.realms import frames as realms_frames
from novel_atlas.realms.synth import synthesize

META_KEYS = {
    "_comment": "comment",
    "_book": "book",
    "_chapters_analyzed": "chapters_analyzed",
    "_evidence": "evidence",
}
DEFAULT_FAMILY_NAME = "默认"
MAX_EXCLUDED_NAMES = 8


def excluded_notes(value):
    """旧文件的排除说明记的是「哪些角色或力量没进阶梯」（键是实体标识），
    不是「哪些境界名是噪声」。它整体属于人工说明，进元信息的备注；
    新的排除清单由扫描器产出，两者语义不同，不能混。
    """
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [f"{key}: {note}" for key, note in value.items()]
    return []


def load_old(path):
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or "realms" not in raw:
        raise SystemExit(f"{path} 不是旧版体系文件（缺少 realms 数组）")
    return raw


def build_scan(old, family_name):
    """把旧结构转成扫描层形状。返回 ``(扫描层, 名字列表)``。"""
    realms = old.get("realms") or []
    if not realms:
        raise SystemExit("旧文件里没有 realms 条目，没什么可迁的")

    names = [realm.get("name") for realm in realms if realm.get("name")]
    first_ch = min((realm.get("first_ch") for realm in realms
                    if isinstance(realm.get("first_ch"), int)), default=None)
    kind = "realm"
    kinds = [realm.get("kind") for realm in realms if realm.get("kind")]
    if kinds and all(item == "technique_tier" for item in kinds):
        kind = "technique_tier"

    scan_realms = []
    for realm in sorted(realms, key=lambda item: (
            item.get("order") if isinstance(item.get("order"), int) else 999,
            str(item.get("name")))):
        scan_realms.append({
            "family_name": family_name,
            "power_kind": kind,
            "name": realm.get("name"),
            "rank": realm.get("order") if isinstance(realm.get("order"), int) else 1,
            "path": realm.get("path"),
            "stages": list(realm.get("stages") or []),
            "first_ch": realm.get("first_ch"),
            "desc": realm.get("desc", ""),
            "aliases": list(realm.get("aliases") or []),
            "origin": "migrated",
            "confidence": 1.0,
            "verified": True,
            "conflicts": [],
            "evidence": realm.get("evidence") or {},
        })

    notes = excluded_notes(old.get("_excluded"))
    meta = {"comment": "", "book": "", "chapters_analyzed": 0, "notes": list(notes),
            "evidence": []}
    for key, value in old.items():
        if key in META_KEYS:
            meta[META_KEYS[key]] = value
        elif key.startswith("_note"):
            meta["notes"].append(f"{key[1:]}: {value}")

    return {
        "schema": "realms-scan/1",
        "note": "迁移基线：由旧 realms.json 等价转换，不是重新扫描的结果",
        "chapters": meta.get("chapters_analyzed") or 0,
        "families": [{"name": family_name, "power_kind": kind, "first_ch": first_ch,
                      "desc": "", "verified": True,
                      "evidence": (scan_realms[0]["evidence"] if scan_realms else None)}],
        "realms": scan_realms,
        "excluded": [],
        "definitions": [], "stages": [], "edges": [], "candidates": [],
        "warnings": ["迁移结果：rank 沿用旧 order，未做语义订正"],
        "meta": meta,
    }, names


def build_overrides(old, scan, family_name):
    """全部写成「已确认」：这样重扫时扫描层变了也改不动迁移结论。"""
    rows = []
    for realm in scan["realms"]:
        rows.append({"name": realm["name"], "action": "accept",
                     "id": None, "family": family_name, "rank": realm["rank"],
                     "stages": realm["stages"], "verified": True,
                     "origin": "migrated"})
    # 旧标识从原文件取回（扫描层里没放标识，合成时才分配）
    old_ids = {realm.get("name"): realm.get("id") for realm in (old.get("realms") or [])}
    for row in rows:
        row["id"] = old_ids.get(row["name"])
    return {
        "schema": realms_frames.OVERRIDES_SCHEMA,
        "families": [{"name": family_name,
                      "power_kind": scan["families"][0]["power_kind"],
                      "action": "accept", "verified": True}],
        "realms": rows,
        "excluded": [],
        "power_history": old.get("power_history") or {},
    }


def backup(path, stamp):
    target = Path(path).parent / realms_frames.BACKUP_FILE
    if not target.exists():
        shutil.copy2(path, target)
        return target
    target = Path(path).parent / f"realms.v1.{stamp}.json"
    shutil.copy2(path, target)
    return target


def run_migrate_realms(args, script: str) -> int:
    """迁移入口的执行体。"""
    book = Path(args.book)
    if not book.is_absolute():
        book = Path.cwd() / book
    if not book.is_dir():
        raise SystemExit(f"书目录不存在：{book}")
    spec = book / realms_frames.REALMS_FILE
    if not spec.is_file():
        raise SystemExit(f"找不到 {spec}\n  这本书可能没有境界体系，不需要迁移")

    old = load_old(spec)
    version = old.get("schema_version")
    if version == realms_frames.SCHEMA_VERSION:
        if args.json:
            print(json.dumps({"book": str(book), "state": "already_v3"}, ensure_ascii=False))
        else:
            print(f"已是 v3，无需迁移：{spec}")
        return 0
    if version not in (None,) and version != realms_frames.SCHEMA_VERSION:
        raise SystemExit(f"不认识的 schema_version={version}，请确认文件来源")

    stamp = datetime.now().strftime("%Y%m%d%H%M%S")
    family_name = args.family_name or DEFAULT_FAMILY_NAME
    scan, _ = build_scan(old, family_name)
    overrides = build_overrides(old, scan, family_name)
    out = synthesize(scan, overrides)

    rows = [(realm["rank"], realm.get("id"), realm["family"], realm["name"])
            for realm in out["realms"]]
    if args.dry_run:
        print(f"将要迁移 {len(out['realms'])} 级 → v3（dry-run，未写文件）")
        print(f"{'rank':>4}  {'id':<10} {'family':<8} name")
        for rank, realm_id, family, name in rows:
            print(f"{rank:>4}  {str(realm_id):<10} {family:<8} {name}")
        print(f"\npower_history 实体数：{len(out['power_history'])}")
        if out["excluded"]:
            print(f"excluded：{len(out['excluded'])} 条（"
                  + "、".join(item["name"] for item in out["excluded"][:MAX_EXCLUDED_NAMES])
                  + "）")
        return 0

    backup_path = backup(spec, stamp)
    (book / realms_frames.SCAN_FILE).write_text(
        json.dumps(scan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (book / realms_frames.OVERRIDES_FILE).write_text(
        json.dumps(overrides, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    spec.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if args.json:
        print(json.dumps({"book": str(book), "state": "migrated",
                          "realms": len(out["realms"]),
                          "families": len(out["families"]),
                          "backup": str(backup_path),
                          "power_history": len(out["power_history"])},
                         ensure_ascii=False))
        return 0
    print(f"迁移完成  {spec}（{len(out['families'])} 个可比域 · {len(out['realms'])} 级）")
    print(f"备份      {backup_path}")
    print(f"扫描基线  {book / realms_frames.SCAN_FILE}")
    print(f"人工层    {book / realms_frames.OVERRIDES_FILE}"
          "（全部 accept，重扫不会改掉迁移结论）")
    if out["power_history"]:
        print(f"战力时间线 {len(out['power_history'])} 个实体，原样保留")
    if out["excluded"]:
        print(f"旧 _excluded → excluded {len(out['excluded'])} 条："
              + "、".join(item["name"] for item in out["excluded"]))
    print("\n下一步：")
    print(f'  python "<SKILL_DIR>/scripts/realms.py" --book "{book}" check realms.json')
    print(f'  python "<SKILL_DIR>/scripts/merge.py" --book "{book}"')
    return 0
