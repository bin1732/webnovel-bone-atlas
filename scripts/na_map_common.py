"""地图模块共用的数值判定（审计与播种都要用）。"""

from __future__ import annotations


def is_num(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def in_pct(value) -> bool:
    """是否落在零到百的画布坐标内。"""
    return is_num(value) and 0 <= value <= 100


def is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def point_in_poly(x: float, y: float, poly: list) -> bool:
    """射线法：点是否在闭合多边形内（零到百的画布坐标）。"""
    inside = False
    count = len(poly)
    for index in range(count):
        x1, y1 = poly[index]
        x2, y2 = poly[(index + 1) % count]
        if (y1 > y) != (y2 > y):
            crossing = (x2 - x1) * (y - y1) / (y2 - y1 + 1e-12) + x1
            if x < crossing:
                inside = not inside
    return inside
