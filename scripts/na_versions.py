"""世界模型版本快照与重跑对比。

快照的用途是回答「重跑之后到底变了什么」：新增与消失的对象、同名对象有没有换标识、
各类条数怎么动。标识稳定性是重点——合并阶段按正名派生标识，同名换标识意味着
下游引用整片失效。
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

COUNTED = ("entities", "relations", "chapters", "foreshadows",
           "places", "concepts", "spatial_relations")
KEYED = ("entities", "places", "foreshadows", "concepts")


def _counts(data: dict) -> dict:
    return {kind: len(data.get(kind) or []) for kind in COUNTED}


def _label_of(item: dict) -> str:
    return item.get("name") or item.get("content") or item.get("fact") or ""


def _ids(data: dict) -> dict:
    """各类对象的 ``{标识: 显示名}``。"""
    out = {}
    for kind in KEYED:
        picked = {}
        for item in data.get(kind) or []:
            if item.get("id"):
                picked[item["id"]] = _label_of(item)
        out[kind] = picked
    return out


def _name_to_id(data: dict) -> dict:
    """``{显示名: 标识}``，用来检测同名对象是否在重跑后换了标识。"""
    out = {}
    for kind in KEYED:
        picked = {}
        for item in data.get(kind) or []:
            name = _label_of(item)
            if name and item.get("id"):
                picked[str(name)] = item["id"]
        out[kind] = picked
    return out


def fingerprint(data: dict) -> str:
    """内容指纹：键排序、紧凑分隔，保证同一份内容永远同一个值。"""
    payload = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def create_snapshot(data: dict, out_dir, label: str = "") -> dict:
    """写一份新快照（版本号顺延），同时刷新 ``latest.json``。"""
    root = Path(out_dir)
    versions = root / "versions"
    versions.mkdir(parents=True, exist_ok=True)
    number = 1
    while (versions / f"v{number}.json").exists():
        number += 1
    meta = data.get("meta") or {}
    snap = {
        "version": number,
        "label": label,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source_title": meta.get("title"),
        "source_file": meta.get("source_file"),
        "coverage": meta.get("coverage"),
        "fingerprint": fingerprint(data),
        "counts": _counts(data),
        "ids": _ids(data),
        "data": data,
    }
    path = versions / f"v{number}.json"
    path.write_text(json.dumps(snap, ensure_ascii=False, indent=2), encoding="utf-8")
    latest = versions / "latest.json"
    latest.write_text(json.dumps(snap, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"version": number, "path": str(path), "latest": str(latest),
            "fingerprint": snap["fingerprint"]}


def _load_snapshot(path):
    obj = json.loads(Path(path).read_text(encoding="utf-8"))
    return obj.get("data", obj)


def diff_snapshots(a_path, b_path) -> dict:
    """两份快照的差异：条数、对象增减、标识稳定性。"""
    left = _load_snapshot(a_path)
    right = _load_snapshot(b_path)

    def setdiff(kind: str, key: str = "id") -> dict:
        ids_a = {item.get(key) for item in left.get(kind) or [] if item.get(key)}
        ids_b = {item.get(key) for item in right.get(kind) or [] if item.get(key)}
        return {"added": sorted(ids_b - ids_a), "removed": sorted(ids_a - ids_b),
                "common": len(ids_a & ids_b)}

    names_a, names_b = _name_to_id(left), _name_to_id(right)
    stability = {}
    for kind in KEYED:
        shared = set(names_a[kind]) & set(names_b[kind])
        changed = {name: [names_a[kind][name], names_b[kind][name]]
                   for name in shared
                   if names_a[kind][name] != names_b[kind][name]}
        stability[kind] = {"changed": changed, "stable": not changed}

    relations_a = left.get("relations") or []
    relations_b = right.get("relations") or []
    if all("id" in row for row in relations_a + relations_b):
        relations = setdiff("relations")
    else:
        relations = {"a": len(relations_a), "b": len(relations_b),
                     "note": "relations 无 id，按数量对比"}

    return {
        "a": str(a_path), "b": str(b_path),
        "counts": {"a": _counts(left), "b": _counts(right), "relations": relations},
        "entities": setdiff("entities"),
        "places": setdiff("places"),
        "foreshadows": setdiff("foreshadows"),
        "concepts": setdiff("concepts"),
        "id_stability": stability,
    }
