"""地图成熟度分级（M0 至 M4），以及分级入口的执行体。

等级不是视觉样式，而是证据能力：
M0 无坐标；M1 只有父级拓扑；M2 有至少三条方向或距离证据；
M3 有多层（位面或父地图下钻）；M4 有时态切片。
"""

from __future__ import annotations

import json
from collections import defaultdict

from novel_atlas.core.book import book_of
from novel_atlas.core.store import ALL_DOMAINS, AtlasStore

DIRECTION_KINDS = ("direction", "distance")
M2_CONSTRAINTS = 3


def _root(place_id, places: dict) -> str:
    """沿父级上溯到地图层根。

    一级地点是地理分支，``map_layer`` 是显式地图层根，两者都终止上溯；
    否则「某国 → 某大陆」会把三层地图压成一个大陆层。
    """
    current = place_id
    seen = set()
    while current in places:
        place = places[current]
        if place.get("level") == 1 or place.get("map_layer"):
            break
        if place.get("parent") not in places or current in seen:
            break
        seen.add(current)
        current = place["parent"]
    return current


def compute_map_levels(data: dict) -> dict:
    """算出全局等级与逐层等级。"""
    places = {place.get("id"): place for place in data.get("places") or [] if place.get("id")}
    layout = data.get("map_layout") if isinstance(data.get("map_layout"), dict) else None
    spatial = data.get("spatial_relations") or []
    if not places:
        return {"global": "M0", "layers": [], "reason": "没有地点数据"}
    if not layout or not (layout.get("nodes") or layout.get("regions")):
        has_topology = any(place.get("parent") in places for place in places.values())
        if has_topology:
            return {"global": "M1", "layers": [],
                    "reason": "没有示意布局，按 places.parent 做拓扑"}
        return {"global": "M0", "layers": [], "reason": "只有地点索引，没有坐标或层级"}

    # 层：根地点加上有地图节点或区域的层。
    layers = sorted({
        node.get("layer") or _root(node.get("place"), places)
        for node in (layout.get("nodes") or [])
        if node.get("place") in places
    } | {
        region.get("layer") for region in (layout.get("regions") or [])
        if region.get("layer") in places
    })
    by_layer = defaultdict(list)
    for relation in spatial:
        if relation.get("kind") not in DIRECTION_KINDS:
            continue
        if relation.get("s") in places:
            by_layer[_root(relation["s"], places)].append(relation)
        if relation.get("t") in places:
            by_layer[_root(relation["t"], places)].append(relation)

    out_layers = []
    for layer_id in layers:
        count = len({relation.get("id") for relation in by_layer.get(layer_id, [])})
        out_layers.append({
            "id": layer_id,
            "name": (places.get(layer_id) or {}).get("name") or layer_id,
            "level": "M2" if count >= M2_CONSTRAINTS else "M1",
            "direction_constraints": count,
        })

    # 多层：至少两个根层都有地图节点，且节点或区域显式标了层。
    explicit_layers = {
        node.get("layer") for node in (layout.get("nodes") or []) if node.get("layer")
    } | {
        region.get("layer") for region in (layout.get("regions") or []) if region.get("layer")
    }
    multi_layer = len({_root(layer, places) for layer in explicit_layers
                       if layer in places}) >= 2
    time_slices = layout.get("time_slices") if isinstance(layout.get("time_slices"), list) else []
    if time_slices:
        level = "M4"
        reason = f"存在 {len(time_slices)} 个时态切片"
    elif multi_layer:
        level = "M3"
        reason = f"存在 {len(explicit_layers)} 个显式层"
    elif any(item["level"] == "M2" for item in out_layers):
        level = "M2"
        reason = "至少一个层有 ≥3 条方向/距离约束"
    else:
        level = "M1"
        reason = "只有示意坐标，没有足够方向证据"
    return {"global": level, "layers": out_layers, "reason": reason,
            "time_slices": len(time_slices)}


def run_map_levels(args, script: str) -> int:
    """分级入口的执行体。"""
    data = AtlasStore(book_of(args.book), needs=ALL_DOMAINS).data
    print(json.dumps(compute_map_levels(data), ensure_ascii=False, indent=2))
    return 0
