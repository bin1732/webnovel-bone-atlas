"""地点域：地理层级、首现章语义、空间关系与二维示意布局。"""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path

from novel_atlas.core.enums import GEO_BRANCHES
from novel_atlas.validate.common import num

# 空间关系（可选）：缺失或空列表不算错误，视图回退是视图行为。
SPATIAL_KINDS = {"direction", "distance", "contain", "adjacent",
                 "portal", "travel_path", "road", "river",
                 "separated_by", "in_between"}
DIRECTION_VALUES = {"north_of", "south_of", "east_of", "west_of",
                    "northeast_of", "northwest_of", "southeast_of",
                    "southwest_of"}
SPATIAL_CONFIDENCE = {"high", "medium", "low"}

# 二维示意布局（可选）
MAP_MODE = "schematic"
MAP_SHAPES = {"land", "sea", "void"}
TERRAIN_KEYS = {"ridges", "rivers", "lakes", "islets"}
ROUTE_KINDS = {"portal", "travel_path", "road", "river"}
MARKER_TYPES = {"city", "sect", "secret", "danger", "place", "none"}

WHITESPACE = re.compile(r"\s+")
QUOTE_LIMIT = 120
VALUE_LIMIT = 40
NOTE_LIMIT = 120
SHORT_NAME_LIMIT = 20
TITLE_LIMIT = 12


def check_levels(data, report, index):
    """地理层级一至四级。

    层级表示地理类型而不是父级深度；旧档案没有这两个字段时跳过。
    """
    places = index.place
    for place in data.get("places") or []:
        level = place.get("level")
        branch = place.get("branch")
        if level is not None:
            if isinstance(level, bool) or not isinstance(level, int) or level not in (1, 2, 3, 4):
                report.err("规则9", f"地点 {place.get('id')} 的 level 必须是 1–4：{level}")
        if branch is not None and branch not in GEO_BRANCHES:
            report.err("规则9", f"地点 {place.get('id')} 的 branch 越界：{branch}")
        if level == 1 and place.get("parent"):
            report.err("规则9", f"L1 地点 {place.get('id')} 不应有 parent：{place['parent']}")
        if (isinstance(level, int) and not isinstance(level, bool)
                and level > 1 and not place.get("parent")):
            report.err("规则9", f"L{level} 地点 {place.get('id')} 没有 parent，L1 不能空")
        parent = places.get(place.get("parent")) if place.get("parent") else None
        if parent:
            parent_level = parent.get("level")
            if isinstance(level, int) and isinstance(parent_level, int):
                # 层级是地理类型（城池、山脉、宗门），不是父级深度，允许跨级：
                # 原文只给出大陆与城池时，城池直接挂大陆是真实关系，
                # 不该逼着虚构一层中间容器。只把「子级类型低于父级」当提示。
                if level < parent_level:
                    report.warn("规则9",
                                f"地点 {place.get('id')} 的 L{level} 低于父级 "
                                f"{parent.get('id')} 的 L{parent_level}"
                                "，检查是否把类型标反（不阻断出图）")
            if branch and parent.get("branch") and branch != parent.get("branch"):
                report.err("规则9", f"地点 {place.get('id')} 的 branch={branch} 与父级 "
                                    f"{parent.get('id')} 不一致")
        # 非一级必须能沿父级走到一级；只在地点本身有层级时检查。
        if (isinstance(level, int) and not isinstance(level, bool)
                and level > 1 and parent):
            current, seen = place, set()
            while (current.get("parent") and current["parent"] in places
                   and current["id"] not in seen):
                seen.add(current["id"])
                current = places[current["parent"]]
            if isinstance(current.get("level"), int) and current["level"] != 1:
                report.err("规则9", f"地点 {place.get('id')} 的路径没有落到 L1："
                                    f"终止于 {current.get('id')}")
    # 地点志分支与地图分层都依赖层级与分支。旧档案没有这两个字段时不判错（兼容旧数据），
    # 但整片缺失会让地点志退化成平铺，聚合成一条警告。
    missing = [place for place in data.get("places") or [] if place.get("level") is None]
    if missing:
        report.warn("规则9", f"{len(missing)} 个地点缺 level/branch：地点志 L1–L4 分支与地图"
                             "分层会退化成分组平铺，补抽时带上这两个字段")


def check_first_ch(data, report, index):
    """首现章语义：首现章不是「建立条目的章」。"""
    places = index.place
    for place in data.get("places") or []:
        parent = places.get(place.get("parent")) if place.get("parent") else None
        if (not parent or place.get("virtual") or place.get("_structure_only")
                or parent.get("_structure_only")):
            continue
        if parent.get("virtual"):
            # 虚拟容器只是挂载点，首现章为零是分类约定，不告警。
            continue
        parent_first, first = parent.get("first_ch"), place.get("first_ch")
        if isinstance(parent_first, int) and isinstance(first, int) and parent_first > first:
            report.warn("字段", f"地点 {place.get('id')} 的 first_ch={first} 早于父级 "
                                f"{parent.get('id')} 的 first_ch={parent_first}，"
                                "检查是否把建立条目的章误当成首现章")
        if parent_first in (None, 0) and isinstance(first, int) and first > 0:
            report.warn("字段", f"地点 {place.get('id')} 的父级 {parent.get('id')} 没有 first_ch，"
                                "检查是否在原文尚未提及时挂接了上级区域")


def check_spatial(data, report, index, chapter_text):
    """空间关系（可选）。"""
    places, ids = index.place, index.ids
    spatial = data.get("spatial_relations")
    if spatial is not None and not isinstance(spatial, list):
        report.err("空间", "spatial_relations 必须是 list")
        spatial = None
    if not spatial:
        return

    chapters_total = (data.get("meta") or {}).get("chapters")

    def in_ch_range(value):
        return (isinstance(value, int) and not isinstance(value, bool)
                and isinstance(chapters_total, int)
                and 1 <= value <= chapters_total)

    def root_of(place_id):
        # 沿父级上溯到根地点；父级指向不存在地点时停在悬空处，不崩。
        seen = set()
        current = place_id
        while current and current in places:
            if current in seen:
                return current
            seen.add(current)
            current = places[current].get("parent")
        return current

    seen_ids = set()
    layer_constraints = Counter()
    for position, relation in enumerate(spatial):
        tag = f"spatial_relations[{position}]"
        if not isinstance(relation, dict):
            report.err("空间", f"{tag} 条目必须是对象")
            continue
        relation_id = relation.get("id")
        if not relation_id:
            report.err("空间", f"{tag} 缺少 id")
        else:
            if not str(relation_id).startswith("sr_"):
                report.err("空间", f"空间关系 id {relation_id} 未使用 sr_ 前缀")
            if relation_id in seen_ids:
                report.err("空间", f"空间关系 id 重复：{relation_id}")
            elif relation_id in ids:
                report.err("空间", f"空间关系 id {relation_id} 与既有条目 {ids[relation_id]} 重复")
            seen_ids.add(relation_id)

        source, target = relation.get("s"), relation.get("t")
        if source not in places:
            report.err("空间", f"空间关系 {relation_id or tag} 起点不存在：{source}")
        if target not in places:
            report.err("空间", f"空间关系 {relation_id or tag} 终点不存在：{target}")
        if source in places and target in places and source == target:
            report.err("空间", f"空间关系 {relation_id or tag} 自环：{source}")

        kind = relation.get("kind")
        if kind not in SPATIAL_KINDS:
            report.err("空间", f"空间关系 {relation_id or tag} kind 越界：{kind}")
        if kind == "direction" and relation.get("value") not in DIRECTION_VALUES:
            report.err("空间", f"空间关系 {relation_id or tag} direction value 越界："
                               f"{relation.get('value')}")
        if relation.get("confidence") not in SPATIAL_CONFIDENCE:
            report.err("空间", f"空间关系 {relation_id or tag} confidence 越界："
                               f"{relation.get('confidence')}")

        first = relation.get("first_ch")
        if not in_ch_range(first):
            report.err("空间", f"空间关系 {relation_id or tag} first_ch 越界：{first}")

        evidence = relation.get("evidence")
        if not isinstance(evidence, dict):
            report.err("空间", f"空间关系 {relation_id or tag} evidence 必须是对象")
            evidence = {}
        evidence_ch = evidence.get("ch")
        if not in_ch_range(evidence_ch):
            report.err("空间", f"空间关系 {relation_id or tag} evidence.ch 越界：{evidence_ch}")
        quote = evidence.get("quote")
        if not isinstance(quote, str) or not quote.strip():
            report.err("空间", f"空间关系 {relation_id or tag} evidence.quote 为空")
        else:
            if len(quote) > QUOTE_LIMIT:
                report.err("空间", f"空间关系 {relation_id or tag} evidence.quote 超过 "
                                   f"{QUOTE_LIMIT} 字")
            if "\n" in quote or "\r" in quote:
                report.err("空间", f"空间关系 {relation_id or tag} evidence.quote 含换行")
            text = chapter_text(evidence_ch) if in_ch_range(evidence_ch) else None
            if (text is not None
                    and WHITESPACE.sub("", quote) not in WHITESPACE.sub("", text)):
                report.warn("证据", f"空间关系 {relation_id or tag} 的 evidence.quote "
                                    "在该章原文中找不到")
        if in_ch_range(evidence_ch) and isinstance(first, int) and evidence_ch != first:
            report.warn("空间", f"证据章 {evidence_ch} 与 first_ch {first} 不一致")

        value = relation.get("value")
        if not isinstance(value, str) or not value.strip():
            report.err("空间", f"空间关系 {relation_id or tag} value 为空")
        elif len(value) > VALUE_LIMIT:
            report.err("空间", f"空间关系 {relation_id or tag} value 超过 {VALUE_LIMIT} 字")

        # 层统计只数方向与距离约束；两端都悬空时无法归层，跳过。
        if kind in ("direction", "distance"):
            anchor = source if source in places else (target if target in places else None)
            if anchor is not None:
                layer_constraints[root_of(anchor)] += 1

    for _layer, count in layer_constraints.items():
        if 1 <= count <= 2:
            report.warn("空间", f"该层仅 {count} 条方向/距离约束，M2 会回退")


def known_assets() -> set:
    """素材清单里参与网页渲染的素材标识。

    工程布局的清单在项目根下，安装布局在 ``assets/`` 下；逐级向上兼容两种位置。
    清单不存在时返回空集合，与未找到清单时一样跳过检查。
    """
    for base in Path(__file__).resolve().parents:
        for sub in (Path("."), Path("assets")):
            manifest = base / sub / "atlas-kit" / "manifest.json"
            if not manifest.is_file():
                continue
            data = json.loads(manifest.read_text(encoding="utf-8"))
            return {item["id"] for item in (data.get("assets", []) + data.get("support_assets", []))
                    if item.get("web")}
    return set()

def check_map_layout(data, report, index):
    """二维示意布局（可选）。缺失时不报错：视图回退是视图行为，不是数据问题。"""
    places = index.place
    layout = data.get("map_layout")
    if layout is None:
        return
    if not isinstance(layout, dict):
        report.err("地图", "map_layout 必须是对象")
        return

    def in_canvas(value):
        return num(value) and 0 <= value <= 100

    def check_point(point, where):
        if (not isinstance(point, list) or len(point) != 2
                or not in_canvas(point[0]) or not in_canvas(point[1])):
            report.err("地图", f"{where} 坐标越界或格式错误：{point}")
            return False
        return True

    def check_points(points, where, min_points, max_points=None):
        if not isinstance(points, list):
            report.err("地图", f"{where} 必须是坐标数组")
            return False
        too_few = len(points) < min_points
        too_many = max_points is not None and len(points) > max_points
        if too_few or too_many:
            span = f"{min_points}–{max_points}" if max_points else f"{min_points} 以上"
            report.err("地图", f"{where} 点数应为 {span}，当前 {len(points)}")
            return False
        ok = True
        for position, point in enumerate(points):
            if not check_point(point, f"{where}[{position}]"):
                ok = False
        return ok

    if layout.get("mode") != MAP_MODE:
        report.err("地图", f"map_layout.mode 必须为 schematic，当前 {layout.get('mode')}")

    note = layout.get("note")
    if not isinstance(note, str) or not note.strip():
        report.err("地图", "map_layout.note 为空")
    else:
        if len(note) > NOTE_LIMIT:
            report.err("地图", f"map_layout.note 超过 {NOTE_LIMIT} 字")
        if "示意" not in note and "非经纬度" not in note:
            report.warn("地图", "note 未含「示意」或「非经纬度」，可能把示意坐标说成精确坐标")

    canvas = layout.get("canvas")
    if (not isinstance(canvas, list) or len(canvas) != 2
            or not num(canvas[0]) or canvas[0] != 100
            or not num(canvas[1]) or canvas[1] != 100):
        report.err("地图", f"canvas 必须为 [100,100]，当前 {canvas}")

    regions = layout.get("regions")
    if regions is None:
        regions = []
    elif not isinstance(regions, list):
        report.err("地图", "regions 必须是 list")
        regions = []
    region_ids = set()
    for position, region in enumerate(regions):
        where = f"regions[{position}]"
        if not isinstance(region, dict):
            report.err("地图", f"{where} 条目必须是对象")
            continue
        region_id = region.get("id")
        if not region_id:
            report.err("地图", f"{where} 缺少 id")
        else:
            if not str(region_id).startswith("r_"):
                report.err("地图", f"区域 id {region_id} 未使用 r_ 前缀")
            if region_id in region_ids:
                report.err("地图", f"区域 id 重复：{region_id}")
            region_ids.add(region_id)
        if not (isinstance(region.get("name"), str) and region["name"].strip()):
            report.err("地图", f"{where} name 为空")
        if region.get("shape") not in MAP_SHAPES:
            report.err("地图", f"{where} shape 越界：{region.get('shape')}")
        if region.get("layer") and region["layer"] not in places:
            report.err("地图", f"{where} layer 不存在：{region['layer']}")
        label_at = region.get("label_at")
        if label_at is not None:
            check_point(label_at, f"区域 {region_id or where} label_at")
        polygon = region.get("polygon")
        if not isinstance(polygon, list) or len(polygon) < 3:
            report.err("地图", f"{where} polygon 至少需要 3 个点")
        else:
            for position_inner, point in enumerate(polygon):
                check_point(point, f"区域 {region_id or where} polygon[{position_inner}]")

    nodes = layout.get("nodes")
    if nodes is None:
        nodes = []
    elif not isinstance(nodes, list):
        report.err("地图", "nodes 必须是 list")
        nodes = []
    node_places = set()
    for position, node in enumerate(nodes):
        where = f"nodes[{position}]"
        if not isinstance(node, dict):
            report.err("地图", f"{where} 条目必须是对象")
            continue
        place_id = node.get("place")
        if place_id not in places:
            report.err("地图", f"{where} place 不存在：{place_id}")
        elif place_id in node_places:
            report.err("地图", f"节点 place 重复：{place_id}")
        node_places.add(place_id)
        if not in_canvas(node.get("x")):
            report.err("地图", f"节点 {place_id or where} x 越界：{node.get('x')}")
        if not in_canvas(node.get("y")):
            report.err("地图", f"节点 {place_id or where} y 越界：{node.get('y')}")
        if node.get("layer") and node["layer"] not in places:
            report.err("地图", f"{where} layer 不存在：{node['layer']}")
        rank = node.get("rank")
        if rank is not None:
            if not (isinstance(rank, int) and not isinstance(rank, bool) and 1 <= rank <= 3):
                report.err("地图", f"{where} rank 越界：{rank}")
        label = node.get("label")
        if label is not None and not isinstance(label, bool):
            report.err("地图", f"{where} label 必须是布尔：{label}")

    if len(nodes) < 5 and len(data.get("places") or []) >= 5:
        report.warn("地图", "示意地图过于稀疏")
    if not regions:
        report.warn("地图", "没有任何区域块，2D 视图只剩点")

    # ---- 地形骨架（装饰层，可选；缺失只告警） ----
    def check_ref_region(reference, where):
        if reference is not None and reference not in region_ids:
            report.err("地图", f"{where} region 不存在：{reference}")

    def check_short_name(name, where):
        if name is not None and (not isinstance(name, str) or len(name) > SHORT_NAME_LIMIT):
            report.err("地图", f"{where} name 超过 {SHORT_NAME_LIMIT} 字或类型错误：{name}")

    terrain = layout.get("terrain")
    if terrain is None:
        report.warn("地图", "2D 地图没有地形骨架，只有色块")
    elif not isinstance(terrain, dict):
        report.err("地图", "terrain 必须是对象")
    else:
        unknown = set(terrain) - TERRAIN_KEYS
        if unknown:
            report.err("地图", f"terrain 含未知子键：{sorted(unknown)}")

        for collection in ("ridges", "rivers"):
            items = terrain.get(collection)
            if items is None:
                continue
            if not isinstance(items, list):
                report.err("地图", f"terrain.{collection} 必须是 list")
                continue
            for position, item in enumerate(items):
                where = f"terrain.{collection}[{position}]"
                if not isinstance(item, dict):
                    report.err("地图", f"{where} 条目必须是对象")
                    continue
                check_points(item.get("points"), f"{where} points", 2)
                width = item.get("width")
                if width is not None and not (num(width) and 0 < width <= 6):
                    report.err("地图", f"{where} width 越界：{width}")
                check_ref_region(item.get("region"), where)
                check_short_name(item.get("name"), where)

        lakes = terrain.get("lakes")
        if lakes is not None:
            if not isinstance(lakes, list):
                report.err("地图", "terrain.lakes 必须是 list")
            else:
                for position, item in enumerate(lakes):
                    where = f"terrain.lakes[{position}]"
                    if not isinstance(item, dict):
                        report.err("地图", f"{where} 条目必须是对象")
                        continue
                    check_points(item.get("polygon"), f"{where} polygon", 3)
                    check_ref_region(item.get("region"), where)

        islets = terrain.get("islets")
        if islets is not None:
            if not isinstance(islets, list):
                report.err("地图", "terrain.islets 必须是 list")
            else:
                for position, item in enumerate(islets):
                    where = f"terrain.islets[{position}]"
                    if not isinstance(item, dict):
                        report.err("地图", f"{where} 条目必须是对象")
                        continue
                    if not in_canvas(item.get("x")):
                        report.err("地图", f"{where} x 越界：{item.get('x')}")
                    if not in_canvas(item.get("y")):
                        report.err("地图", f"{where} y 越界：{item.get('y')}")
                    radius = item.get("r")
                    if not (num(radius) and 0 < radius <= 5):
                        report.err("地图", f"{where} r 越界：{radius}")
                seaish = any(isinstance(region, dict) and region.get("shape") in ("sea", "void")
                             for region in (regions or []))
                if seaish and len(islets) < 4:
                    report.warn("地图", "岛链偏少，海面会显得空")

    # ---- 航路（可选；缺失不告警） ----
    routes = layout.get("routes")
    if routes is not None:
        if not isinstance(routes, list):
            report.err("地图", "routes 必须是 list")
        elif not routes:
            report.warn("地图", "跨区航路未配置")
        else:
            for position, route in enumerate(routes):
                where = f"routes[{position}]"
                if not isinstance(route, dict):
                    report.err("地图", f"{where} 条目必须是对象")
                    continue
                source, target = route.get("s"), route.get("t")
                if source not in places:
                    report.err("地图", f"{where} s 不存在：{source}")
                if target not in places:
                    report.err("地图", f"{where} t 不存在：{target}")
                if source in places and target in places and source == target:
                    report.err("地图", f"{where} 自环：{source}")
                if route.get("kind") not in ROUTE_KINDS:
                    report.err("地图", f"{where} kind 越界：{route.get('kind')}")
                curve = route.get("curve")
                if curve is not None:
                    check_points(curve, f"{where} curve", 1, 6)
                label = route.get("label")
                if label is not None and (not isinstance(label, str)
                                          or len(label) > SHORT_NAME_LIMIT):
                    report.err("地图", f"{where} label 超过 {SHORT_NAME_LIMIT} 字或类型错误：{label}")

    # ---- 网页版视觉层（可选） ----
    atlas = layout.get("atlas")
    if atlas is None:
        return
    if not isinstance(atlas, dict):
        report.err("地图", "atlas 必须是对象")
        return

    assets = known_assets()

    title = atlas.get("title")
    if title is not None:
        if not isinstance(title, dict):
            report.err("地图", "atlas.title 必须是对象")
        else:
            if not (isinstance(title.get("text"), str) and title["text"].strip()):
                report.err("地图", "atlas.title.text 为空")
            elif len(title["text"]) > TITLE_LIMIT:
                report.err("地图", f"atlas.title.text 超过 {TITLE_LIMIT} 字")
            if title.get("direction") not in (None, "vertical", "horizontal"):
                report.err("地图", f"atlas.title.direction 越界：{title.get('direction')}")
            for key in ("x", "y"):
                if title.get(key) is not None and not in_canvas(title[key]):
                    report.err("地图", f"atlas.title.{key} 越界：{title[key]}")
            if title.get("size") is not None and not (num(title["size"]) and 1 <= title["size"] <= 8):
                report.err("地图", f"atlas.title.size 越界：{title.get('size')}")

    seal = atlas.get("seal")
    if seal is not None:
        if not isinstance(seal, dict):
            report.err("地图", "atlas.seal 必须是对象")
        else:
            if not (isinstance(seal.get("ch"), str) and len(seal["ch"]) == 1):
                report.err("地图", "atlas.seal.ch 必须是单字")
            for key in ("x", "y"):
                if seal.get(key) is not None and not in_canvas(seal[key]):
                    report.err("地图", f"atlas.seal.{key} 越界：{seal[key]}")

    compass = atlas.get("compass")
    if compass is not None and compass is not False:
        if not isinstance(compass, dict):
            report.err("地图", "atlas.compass 必须是对象或 false")
        else:
            for key in ("x", "y", "size"):
                if compass.get(key) is not None and not in_canvas(compass[key]):
                    report.err("地图", f"atlas.compass.{key} 越界：{compass[key]}")
            if compass.get("opacity") is not None and not (num(compass["opacity"])
                                                           and 0 <= compass["opacity"] <= 1):
                report.err("地图", f"atlas.compass.opacity 越界：{compass.get('opacity')}")

    markers = atlas.get("markers")
    if markers is not None:
        if not isinstance(markers, dict):
            report.err("地图", "atlas.markers 必须是对象")
        else:
            for place_id, kind in markers.items():
                if place_id not in node_places:
                    report.err("地图", f"atlas.markers 引用了不存在的节点：{place_id}")
                if kind not in MARKER_TYPES:
                    report.err("地图", f"atlas.markers[{place_id}] 类型越界：{kind}")

    stamps = atlas.get("stamps")
    if stamps is not None:
        if not isinstance(stamps, list):
            report.err("地图", "atlas.stamps 必须是 list")
        else:
            for position, stamp in enumerate(stamps):
                where = f"atlas.stamps[{position}]"
                if not isinstance(stamp, dict):
                    report.err("地图", f"{where} 条目必须是对象")
                    continue
                asset = stamp.get("asset")
                if not isinstance(asset, str) or not asset:
                    report.err("地图", f"{where} asset 为空")
                elif assets and asset not in assets:
                    report.err("地图", f"{where} asset 不在 atlas-kit：{asset}")
                attach = stamp.get("attach")
                if attach is not None:
                    if attach not in node_places:
                        report.err("地图", f"{where} attach 不存在：{attach}")
                elif not (in_canvas(stamp.get("x")) and in_canvas(stamp.get("y"))):
                    report.err("地图", f"{where} 缺少 attach 或合法 x/y")
                if stamp.get("layer") and stamp["layer"] not in places:
                    report.err("地图", f"{where} layer 不存在：{stamp['layer']}")
                if stamp.get("w") is not None and not (num(stamp["w"]) and 1 <= stamp["w"] <= 40):
                    report.err("地图", f"{where} w 越界：{stamp.get('w')}")
                if stamp.get("opacity") is not None and not (num(stamp["opacity"])
                                                             and 0 <= stamp["opacity"] <= 1):
                    report.err("地图", f"{where} opacity 越界：{stamp.get('opacity')}")
                if stamp.get("rotation") is not None and not (num(stamp["rotation"])
                                                              and -180 <= stamp["rotation"] <= 180):
                    report.err("地图", f"{where} rotation 越界：{stamp.get('rotation')}")
                if stamp.get("markerOffset") is not None and not (num(stamp["markerOffset"])
                                                                  and -10 <= stamp["markerOffset"] <= 10):
                    report.err("地图", f"{where} markerOffset 越界：{stamp.get('markerOffset')}")
