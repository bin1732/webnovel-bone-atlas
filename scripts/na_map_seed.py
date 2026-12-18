"""节点播种：从地点的父子关系给已有地图层补缺失节点。

只补不覆盖：已有节点的地点不动；摆不下就记原因，不硬塞。
坐标按「锚点 + 同心环」找空位，环不够时退到整层多边形里离锚点最近的网格点。
"""

from __future__ import annotations

import math

from novel_atlas.map.common import is_num, point_in_poly

RINGS = (5, 8, 12, 16, 20, 26, 32, 38, 44)
RING_STEPS = 24
GRID_RANGE = range(2, 99, 3)


def _is_map_root(place: dict) -> bool:
    return bool(place.get("map_layer")) or place.get("level") == 1


def _map_root_of(place_id, by_id: dict):
    current, seen = by_id.get(place_id), set()
    while current and current.get("id") not in seen:
        seen.add(current["id"])
        if _is_map_root(current):
            return current["id"]
        current = by_id.get(current.get("parent"))
    return None


def _hash01(text: str) -> float:
    """把标识散成零到一的稳定小数：同一地点每次播种的起始角度一致。"""
    return (sum(ord(char) * (index + 1) for index, char in enumerate(text)) % 10000) / 10000


def _clamp_pct(value: float) -> float:
    return max(1.0, min(99.0, value))


def seed_nodes(data: dict, levels=(2,), layer=None, min_dist: float = 4.5):
    """给已有地图层补缺失节点，返回 ``(新增节点, 跳过原因)``。"""
    layout = data.get("map_layout") or {}
    places = data.get("places") or []
    by_id = {place["id"]: place for place in places if place.get("id")}
    nodes = list(layout.get("nodes") or [])
    node_by_place = {node.get("place"): node for node in nodes}
    layers = {region.get("layer") for region in layout.get("regions") or [] if region.get("layer")}
    layers |= {node.get("layer") for node in nodes if node.get("layer")}
    polygons: dict = {}
    for region in layout.get("regions") or []:
        layer_id, polygon = region.get("layer"), region.get("polygon")
        if layer_id and isinstance(polygon, list) and len(polygon) >= 3:
            polygons.setdefault(layer_id, []).append(polygon)

    targets = []
    skipped: list = []
    for place in places:
        place_id, level = place.get("id"), place.get("level")
        if (not place_id or place_id in node_by_place
                or level not in levels or place.get("virtual")):
            continue
        root = _map_root_of(place_id, by_id)
        if not root or root not in layers:
            continue
        if layer and root != layer:
            continue
        parent_node = node_by_place.get(place.get("parent") or "")
        child_nodes = [node_by_place[child["id"]] for child in places
                       if child.get("parent") == place_id and child["id"] in node_by_place]
        if parent_node:
            anchor_x, anchor_y = parent_node["x"], parent_node["y"]
        elif child_nodes:
            anchor_x = sum(node["x"] for node in child_nodes) / len(child_nodes)
            anchor_y = sum(node["y"] for node in child_nodes) / len(child_nodes)
        else:
            polys = polygons.get(root) or []
            if polys:
                xs = [point[0] for poly in polys for point in poly]
                ys = [point[1] for poly in polys for point in poly]
                anchor_x, anchor_y = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
            else:
                siblings = [node for node in nodes if node.get("layer") == root]
                if not siblings:
                    skipped.append((place_id, "没有区域多边形，也没有同层节点作锚点"))
                    continue
                anchor_x = sum(node["x"] for node in siblings) / len(siblings)
                anchor_y = sum(node["y"] for node in siblings) / len(siblings)
        targets.append((place, root, anchor_x, anchor_y))

    targets.sort(key=lambda item: (item[0].get("first_ch") or 9999, item[0].get("name") or ""))
    occupied = [(node["x"], node["y"]) for node in nodes
                if is_num(node.get("x")) and is_num(node.get("y"))]
    added = []
    for place, root, anchor_x, anchor_y in targets:
        polys = polygons.get(root) or []
        base = _hash01(place["id"]) * 2 * math.pi
        placed = None
        for ring in RINGS:
            for step in range(RING_STEPS):
                angle = base + step * 2 * math.pi / RING_STEPS
                x = _clamp_pct(anchor_x + math.cos(angle) * ring)
                y = _clamp_pct(anchor_y + math.sin(angle) * ring)
                if polys and not any(point_in_poly(x, y, poly) for poly in polys):
                    continue
                if any(math.hypot(x - ox, y - oy) < min_dist for ox, oy in occupied):
                    continue
                placed = (round(x, 1), round(y, 1))
                break
            if placed:
                break
        if not placed:
            grid = []
            for x in GRID_RANGE:
                for y in GRID_RANGE:
                    if polys and not any(point_in_poly(x, y, poly) for poly in polys):
                        continue
                    if any(math.hypot(x - ox, y - oy) < min_dist for ox, oy in occupied):
                        continue
                    grid.append((math.hypot(x - anchor_x, y - anchor_y), x, y))
            if grid:
                grid.sort()
                _, x, y = grid[0]
                placed = (float(x), float(y))
        if not placed:
            skipped.append((place["id"], "找不到不与现有节点冲突的位置"))
            continue
        added.append({"place": place["id"], "x": placed[0], "y": placed[1],
                      "layer": root, "rank": 2, "label": True})
        occupied.append(placed)
    return added, skipped
