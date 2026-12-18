"""境界的终端报告：扫描结果与待确认清单。"""

from __future__ import annotations

from novel_atlas.merge.realms import PENDING_FILE, pending_status, read_pending
from novel_atlas.realms.io import read_scan

MAX_REVIEW_ROWS = 40
MAX_LOW_CONFIDENCE_ROWS = 15
MAX_EXCLUDED_NAMES = 12


def report(scan):
    families = scan.get("families") or []
    realms = scan.get("realms") or []
    print(f"扫描 {scan.get('chapters', 0)} 章 → {len(families)} 个可比域 · "
          f"{len(realms)} 级 · {len(scan.get('excluded') or [])} 条排除 · "
          f"{len(scan.get('definitions') or [])} 句定义")
    for family in families:
        rows = [realm for realm in realms if realm["family_name"] == family["name"]]
        print(f"\n[{family['name']}] {family['power_kind']} · {len(rows)} 级"
              + (f" · 首现 ch{family['first_ch']}" if family.get("first_ch") else ""))
        for realm in sorted(rows, key=lambda item: (item["rank"], item["name"])):
            stages = "、".join(realm["stages"]) if realm["stages"] else "-"
            print(f"  {realm['rank']:>3}  {realm['name']:<6} {realm['origin']:<8} "
                  f"conf={realm['confidence']:<4} 小境：{stages}")
    if scan.get("excluded"):
        names = "、".join(item["name"] for item in scan["excluded"][:MAX_EXCLUDED_NAMES])
        print(f"\n排除 {len(scan['excluded'])} 条：{names}")
    for warning in scan.get("warnings") or []:
        print(f"\n! {warning}")


def review(book):
    scan = read_scan(book)
    realms = scan.get("realms") or []
    print(f"待确认 {len(realms)} 条（按可疑度排序，先看最上面的）\n")
    ordered = sorted(realms, key=lambda item: (item["confidence"], item["name"]))
    for index, realm in enumerate(ordered[:MAX_REVIEW_ROWS], 1):
        coordinate = (realm.get("evidence") or {}).get("coordinate", "")
        print(f"{index:>2}. {realm['name']:<8} origin={realm['origin']:<8} "
              f"conf={realm['confidence']:<4} {coordinate:<10} "
              f"{realm['family_name']} rank={realm['rank']}")
        for conflict in realm.get("conflicts") or []:
            print(f"    → 与 {conflict['with']} 冲突：{conflict.get('note', '')}")
        if not realm.get("verified"):
            print(f"    → 确认：{{\"name\": \"{realm['name']}\", \"action\": \"accept\"}}")

    todo = [item for item in read_pending(book)
            if pending_status(item) == "pending" and item.get("seen")]
    if todo:
        names = "、".join(item["name"] for item in todo[:8])
        print(f"\n抽取阶段发现 {len(todo)} 个体系里没有的境界名，还没处理：对照原文确认后，"
              f"把结论写进 {PENDING_FILE}（{names}）")

    realm_names = {realm["name"] for realm in realms}
    low = [item for item in (scan.get("candidates") or [])
           if item["confidence"] <= 0.5 and item["name"] not in realm_names]
    if low:
        print(f"\n低置信候选 {len(low)} 条（多为形态误召，可批量 exclude）：")
        for item in low[:MAX_LOW_CONFIDENCE_ROWS]:
            print(f"  - {item['name']:<8} conf={item['confidence']} first=ch{item.get('first_ch')}")
    print("\n改完 overrides（realms.overrides.json）后跑：realms.py --book <书目录> synthesize")
