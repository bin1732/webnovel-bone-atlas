"""地图审计：示意布局与视觉层的字段、双尺度与几何校验。

渲染侧的规则在页面脚本里；这里只判断数据能不能按那些规则画出来，
以及显式配置有没有把主图塞满。返回诊断容器的字典形态。
"""

from __future__ import annotations

import math
from pathlib import Path

from novel_atlas.core.diagnostics import Report
from novel_atlas.map.common import in_pct, is_int, is_num, point_in_poly
from novel_atlas.map.context import atlas_asset_ids

MARKER_TYPES = {"city", "sect", "secret", "danger", "place", "none"}
ROUTE_KINDS = {"portal", "travel_path", "road", "river"}
REGION_SHAPES = {"land", "sea", "void"}
TERRAIN_KEYS = {"ridges", "rivers", "lakes", "islets"}

# 主图双尺度：与页面脚本同一套默认值。
STAMP_POLICIES = {"all", "landmarks", "containers", "none"}
REGION_SIZINGS = {"stamp-count", "extent", "content", "authored"}
DETAIL_MODES = {"pixel-field", "list"}
REGION_RADIUS_DEFAULTS = {"base": 3.2, "step": 1.6, "min": 3.2, "max": 14}
DETAIL_GRID_RANGE = (48, 240)
# 派生区域的半径超过画布宽度的这个比例时，相邻区域基本会被互相截断。
REGION_RADIUS_WARN = 25
CLAIM_KEYS = ("所属", "归属", "阵营", "势力", "领地", "控制",
              "占据", "占领", "治下")


def _place_levels(data: dict) -> dict:
    """地点的地理层级：优先数据里的层级，旧数据按父级深度退化。"""
    by_id = {place.get("id"): place for place in data.get("places") or [] if place.get("id")}
    out: dict = {}

    def level_of(place_id, seen: tuple = ()) -> int:
        if place_id in out:
            return out[place_id]
        place = by_id.get(place_id)
        if not place:
            return 0
        level = place.get("level")
        if is_int(level) and 1 <= level <= 4:
            out[place_id] = level
            return level
        parent = place.get("parent")
        depth = level_of(parent, seen + (place_id,)) if parent and parent not in seen else 0
        out[place_id] = min(4, depth + 1)
        return out[place_id]

    for place_id in by_id:
        level_of(place_id)
    return out


def _place_facts(data: dict) -> dict:
    """每个地点的层级事实：层级、三级嵌套深度、所在二级（没有则退到一级）、直接子地点数。"""
    places = [place for place in data.get("places") or [] if place.get("id")]
    by_id = {place["id"]: place for place in places}
    levels = _place_levels(data)
    kids: dict = {}
    for place in places:
        if place.get("parent") in by_id:
            kids[place["parent"]] = kids.get(place["parent"], 0) + 1
    facts: dict = {}
    for place_id, place in by_id.items():
        chain, current, seen = [], place.get("parent"), {place_id}
        while current and current not in seen:
            seen.add(current)
            chain.append(current)
            current = by_id.get(current, {}).get("parent")
        facts[place_id] = {
            "level": levels.get(place_id, 0),
            "l3_depth": sum(1 for ancestor in chain if levels.get(ancestor) == 3),
            "owner": (next((ancestor for ancestor in chain if levels.get(ancestor) == 2), None)
                      or next((ancestor for ancestor in chain if levels.get(ancestor) == 1), None)),
            "kids": kids.get(place_id, 0),
        }
    return facts


def _audit_two_scale(data: dict, atlas: dict, nodes: list, report, stats: dict) -> dict:
    """主图双尺度：贴图策略、区域面积口径、局部图取值的校验与提示。

    只看数据、不重算渲染：自动配图的名额由页面运行时决定，这里能确定的是
    显式配置有没有把主图重新塞满。返回归一后的配置。
    """
    policy = atlas.get("stampPolicy", "landmarks")
    if policy not in STAMP_POLICIES:
        report.err("map", f"atlas.stampPolicy 必须是 all/landmarks/containers/none：{policy}")
        policy = "landmarks"
    max_per = atlas.get("maxPerRegion", 2)
    if not is_int(max_per) or max_per < 0:
        report.err("map", "atlas.maxPerRegion 必须是非负整数")
        max_per = 2
    sizing = atlas.get("regionSizing")
    if sizing is None:
        # 没写区域口径时：全量策略沿用旧的按素材内容撑开，其余按贴图数量。
        sizing = "content" if policy == "all" else "stamp-count"
    elif sizing not in REGION_SIZINGS:
        report.err("map", f"atlas.regionSizing 必须是 stamp-count/extent/content/authored：{sizing}")
        sizing = "stamp-count"

    radius = atlas.get("regionRadius", {})
    if not isinstance(radius, dict):
        report.err("map", "atlas.regionRadius 必须是对象")
        radius = {}
    values, radius_ok = dict(REGION_RADIUS_DEFAULTS), True
    for key, default in REGION_RADIUS_DEFAULTS.items():
        if key not in radius:
            continue
        if not is_num(radius[key]):
            report.err("map", f"atlas.regionRadius.{key} 必须是数字")
            radius_ok = False
        else:
            values[key] = radius[key]
    if radius_ok:
        if not values["min"] <= values["base"] <= values["max"]:
            report.err("map", "atlas.regionRadius 需满足 min <= base <= max")
            radius_ok = False
        if not values["step"] > 0:
            report.err("map", "atlas.regionRadius.step 必须 > 0")
            radius_ok = False
    padding = atlas.get("regionPadding", 0.8)
    if not is_num(padding) or padding < 0:
        report.err("map", "atlas.regionPadding 必须是 >= 0 的数字")

    detail = atlas.get("detailView", {})
    if not isinstance(detail, dict):
        report.err("map", "atlas.detailView 必须是对象")
        detail = {}
    for key in ("enabled", "stamps"):
        if key in detail and not isinstance(detail[key], bool):
            report.err("map", f"atlas.detailView.{key} 必须是布尔")
    if "mode" in detail and detail["mode"] not in DETAIL_MODES:
        report.err("map", f"atlas.detailView.mode 必须是 pixel-field/list：{detail['mode']}")
    low, high = DETAIL_GRID_RANGE
    grid = detail.get("grid", 120)
    if not is_int(grid) or not low <= grid <= high:
        report.err("map", f"atlas.detailView.grid 必须是 {low}–{high} 的整数")
    depth = detail.get("maxDepth", 4)
    if not is_int(depth) or not 1 <= depth <= 4:
        report.err("map", "atlas.detailView.maxDepth 必须是 1–4 的整数")
    if detail.get("stamps") is True:
        report.warn("map", "atlas.detailView.stamps=true 不会生效："
                           "局部图不加载任何 stamp 素材，只用几何符号")

    stats["stampPolicy"] = policy
    stats["maxPerRegion"] = max_per
    stats["regionSizing"] = sizing
    stats["detailView"] = detail.get("mode", "pixel-field") if detail.get("enabled", True) else "off"

    place_by_id = {place.get("id"): place for place in data.get("places") or [] if place.get("id")}
    facts = _place_facts(data)
    node_places = {node.get("place") for node in nodes
                   if isinstance(node, dict) and node.get("place")}
    attach = [stamp.get("attach") for stamp in (atlas.get("stamps") or [])
              if isinstance(stamp, dict)]

    def attrs_of(place_id):
        place = place_by_id.get(place_id) or {}
        return place.get("attrs") if isinstance(place.get("attrs"), dict) else {}

    def name_of(place_id):
        return str((place_by_id.get(place_id) or {}).get("name") or place_id or "（无）")

    # 属性是自由字段，写错只提示、不阻断。
    for place_id in place_by_id:
        attrs, fact = attrs_of(place_id), facts.get(place_id)
        forced = attrs.get("mainStamp") is True
        if "mainStamp" in attrs and not forced:
            report.warn("map", f"地点「{name_of(place_id)}」({place_id}) 的 attrs.mainStamp "
                               "只认 true，当前值不生效")
        elif forced and fact and (fact["level"] == 4
                                  or (fact["level"] == 3 and fact["l3_depth"] >= 1)):
            report.warn("map", f"地点「{name_of(place_id)}」({place_id}) 标了 attrs.mainStamp，"
                               "被强制提上主图；这类例外多了主图又会变密")
        if "extent" in attrs and not (is_num(attrs["extent"]) and attrs["extent"] > 0):
            report.warn("map", f"地点「{name_of(place_id)}」({place_id}) 的 attrs.extent 应为正数"
                               "（顶替 L3 根数量参与区域半径），当前值已被忽略")

    # 显式挂接永远优先：四级与嵌套三级的院落会照画，这里只提醒作者。
    if policy != "all":
        for place_id in attach:
            fact = facts.get(place_id)
            if not fact:
                continue
            if fact["level"] == 4 or (fact["level"] == 3 and fact["l3_depth"] >= 1):
                if attrs_of(place_id).get("mainStamp") is True:
                    continue
                kind = "嵌套 L3" if fact["level"] == 3 else "L4 院落细节"
                report.warn("map",
                            f"atlas.stamps 显式给「{name_of(place_id)}」({place_id}) 配了图："
                            f"它属于「{kind}」，按当前 stampPolicy={policy} 本该只进局部图。"
                            "显式配置优先，主图仍会画它；想去掉就删掉这条 attach，"
                            "确实要留在主图就标 places[].attrs.mainStamp: true")

    # 自动配图有名额上限、显式的不受限：同一二级的显式三级根贴图超出上限，
    # 就是主图变密的来源。
    if policy in ("landmarks", "containers"):
        explicit_roots: dict = {}
        for place_id in attach:
            fact = facts.get(place_id)
            if fact and place_id in node_places and fact["level"] == 3 and fact["l3_depth"] == 0:
                explicit_roots.setdefault(fact["owner"] or "@root", []).append(place_id)
        for owner, ids in explicit_roots.items():
            if len(ids) > max_per:
                report.warn("map",
                            f"区域「{name_of(owner)}」下有 {len(ids)} 张显式 L3 根 stamp，"
                            f"超过 maxPerRegion={max_per}"
                            f"（{'、'.join(name_of(item) for item in ids)}）："
                            "显式配置不受上限约束，这一块的主图仍会偏密")

    # 区域半径只跟可见三级根数量走：被上限截断、或大到会互相挤压时提示。
    if sizing in ("stamp-count", "extent") and radius_ok:
        counts: dict = {}
        for place_id in node_places:
            fact = facts.get(place_id)
            if fact and fact["level"] == 3 and fact["l3_depth"] == 0 and fact["owner"]:
                counts[fact["owner"]] = counts.get(fact["owner"], 0) + 1
        for owner, count in counts.items():
            used, extent = count, None
            attrs = attrs_of(owner)
            if sizing == "extent" and is_num(attrs.get("extent")) and attrs["extent"] > 0:
                used = extent = attrs["extent"]
            raw = values["base"] + values["step"] * math.sqrt(used)
            radius_value = min(max(raw, values["min"]), values["max"])
            why = f"按 extent={extent}" if extent else f"有 {count} 个 L3 根地标"
            if raw > values["max"] * 1.1:
                report.warn("map", f"区域「{name_of(owner)}」{why}，区域半径 {raw:.1f} 被 "
                                   f"regionRadius.max={values['max']} 截断："
                                   "再多地标区域也不再变大")
            elif radius_value > REGION_RADIUS_WARN:
                report.warn("map", f"区域「{name_of(owner)}」{why}，区域半径 {radius_value:.1f} "
                                   f"超过画布宽度的 {REGION_RADIUS_WARN}%："
                                   "相邻区域会被互相截断，建议调小 regionRadius.base/step")
    return {"stampPolicy": policy, "maxPerRegion": max_per, "regionSizing": sizing,
            "regionRadius": values, "regionPadding": padding if is_num(padding) else 0.8}


def _audit_regions(data, regions, report, place_by_id, levels, asset_ids) -> tuple[set, set]:
    region_ids: set = set()
    region_layers: set = set()
    for index, region in enumerate(regions):
        where = f"regions[{index}]"
        if not isinstance(region, dict):
            report.err("map", f"{where} 不是对象")
            continue
        region_id = region.get("id")
        if not isinstance(region_id, str) or not region_id.startswith("r_"):
            report.err("map", f"{where}.id 必须以 r_ 开头")
        elif region_id in region_ids:
            report.err("map", f"{where}.id 重复：{region_id}")
        else:
            region_ids.add(region_id)
        if not region.get("name"):
            report.err("map", f"{where}.name 不能为空")
        if region.get("shape") not in REGION_SHAPES:
            report.err("map", f"{where}.shape 必须是 land/sea/void")
        if region.get("base") and region["base"] not in asset_ids:
            report.err("map", f"{where}.base 不在可用底件：{region['base']}")
        if "baseOpacity" in region and (not is_num(region["baseOpacity"])
                                        or not 0 <= region["baseOpacity"] <= 1):
            report.err("map", f"{where}.baseOpacity 必须在 0–1")
        polygon = region.get("polygon")
        if (not isinstance(polygon, list) or len(polygon) < 3
                or not all(isinstance(point, list) and len(point) == 2
                           and in_pct(point[0]) and in_pct(point[1]) for point in polygon)):
            report.err("map", f"{where}.polygon 至少 3 个 0–100 的 [x,y] 点")
        label_at = region.get("label_at")
        if label_at is not None and not (isinstance(label_at, list) and len(label_at) == 2
                                         and in_pct(label_at[0]) and in_pct(label_at[1])):
            report.err("map", f"{where}.label_at 必须是 0–100 的 [x,y]")
        layer = region.get("layer")
        if layer:
            if layer not in place_by_id:
                report.err("map", f"{where}.layer 指向不存在的 place：{layer}")
            else:
                region_layers.add(layer)
                level = levels.get(layer)
                if level is not None and level not in (1, 2):
                    # 渲染侧对非一、二级的区域直接丢弃，必须在这里报出来：
                    # 区域一定画不出来，属于数据建模错误。
                    report.err("map",
                               f"{where}（{region_id}「{region.get('name')}」）.layer 指向 "
                               f"{layer}（L{level}）：区域面只支持 L1/L2，这条区域不会渲染；"
                               "要画这个区域请指向它的 L1/L2 祖先，或改用 nodes/stamp")
                place_name = place_by_id[layer].get("name")
                if region.get("name") and place_name and region["name"] != place_name:
                    report.warn("map",
                                f"{where}.name「{region['name']}」与 layer 地点「{place_name}」不一致；"
                                "区域名应与层根同名，不额外加大陆/海域/秘境等后缀")
    return region_ids, region_layers


def _audit_nodes(nodes, report, place_ids) -> tuple[set, set, dict]:
    node_places: set = set()
    node_layers: set = set()
    layer_count: dict = {}
    for index, node in enumerate(nodes):
        where = f"nodes[{index}]"
        if not isinstance(node, dict):
            report.err("map", f"{where} 不是对象")
            continue
        place = node.get("place")
        if place not in place_ids:
            report.err("map", f"{where}.place 不存在：{place}")
        if place in node_places:
            report.err("map", f"{where}.place 重复：{place}")
        node_places.add(place)
        if not in_pct(node.get("x")) or not in_pct(node.get("y")):
            report.err("map", f"{where}.x / y 必须是 0–100")
        if node.get("rank", 2) not in (1, 2, 3):
            report.err("map", f"{where}.rank 必须是 1/2/3")
        if "label" in node and not isinstance(node["label"], bool):
            report.err("map", f"{where}.label 必须是布尔")
        if node.get("layer"):
            if node["layer"] not in place_ids:
                report.err("map", f"{where}.layer 指向不存在的 place：{node['layer']}")
            else:
                node_layers.add(node["layer"])
                layer_count[node["layer"]] = layer_count.get(node["layer"], 0) + 1
    return node_places, node_layers, layer_count


def _audit_political(data, political, report, place_by_id, nodes) -> None:
    """势力面：势力必须是组织实体，地点与层必须存在，没有多边形时要有地点可算范围。"""
    entities = {entity.get("id"): entity for entity in data.get("entities") or []
                if entity.get("id")}
    for index, region in enumerate(political):
        where = f"political_regions[{index}]"
        if not isinstance(region, dict):
            report.err("map", f"{where} 不是对象")
            continue
        org = region.get("org")
        if org not in entities:
            report.err("map", f"{where}.org 指向不存在的实体：{org}")
        elif entities[org].get("type") != "org":
            report.err("map", f"{where}.org 不是 org 类型：{org}")
        ids = region.get("places")
        if ids is not None and not isinstance(ids, list):
            report.err("map", f"{where}.places 必须是数组")
            ids = []
        for place_id in ids or []:
            if place_id not in place_by_id:
                report.err("map", f"{where}.places 指向不存在的 place：{place_id}")
        layers = region.get("layers")
        if layers is not None and not isinstance(layers, list):
            report.err("map", f"{where}.layers 必须是数组")
            layers = []
        for layer_id in (layers or []) + ([region["layer"]] if region.get("layer") else []):
            if layer_id not in place_by_id:
                report.err("map", f"{where}.layer 指向不存在的 place：{layer_id}")
        polygon = region.get("polygon")
        if polygon is not None and (not isinstance(polygon, list) or len(polygon) < 3
                                    or not all(isinstance(point, list) and len(point) == 2
                                               and in_pct(point[0]) and in_pct(point[1])
                                               for point in polygon)):
            report.err("map", f"{where}.polygon 至少 3 个 0–100 的 [x,y] 点")
        label_at = region.get("label_at")
        if label_at is not None and not (isinstance(label_at, list) and len(label_at) == 2
                                         and in_pct(label_at[0]) and in_pct(label_at[1])):
            report.err("map", f"{where}.label_at 必须是 0–100 的 [x,y]")
        opacity = region.get("opacity")
        if opacity is not None and (not is_num(opacity) or not 0 <= opacity <= 1):
            report.err("map", f"{where}.opacity 必须在 0–1")
        if not ids and not (isinstance(polygon, list) and len(polygon) >= 3):
            report.warn("map", f"{where} 既没有 places 也没有 polygon：势力面没有几何，画不出来")

    # 势力漏图：一、二级地点在属性里点名了某个组织，却没有任何势力面覆盖它。
    # 只在已经启用势力面时检查，避免可选功能产生噪音。
    org_names = {}
    for entity_id, entity in entities.items():
        if entity.get("type") != "org":
            continue
        names = [entity.get("name")] + list(entity.get("aliases") or [])
        org_names[entity_id] = [name for name in names if isinstance(name, str) and name]
    node_xy = {node.get("place"): (node.get("x"), node.get("y")) for node in nodes
               if node.get("place") in place_by_id
               and is_num(node.get("x")) and is_num(node.get("y"))}
    covered: set = set()
    for region in political:
        if not isinstance(region, dict):
            continue
        for place_id in region.get("places") or []:
            if isinstance(place_id, str):
                covered.add(place_id)
        polygon = region.get("polygon")
        if (isinstance(polygon, list) and len(polygon) >= 3
                and all(isinstance(point, list) and len(point) == 2
                        and is_num(point[0]) and is_num(point[1]) for point in polygon)):
            for place_id, (x, y) in node_xy.items():
                if point_in_poly(x, y, polygon):
                    covered.add(place_id)
    for place in data.get("places") or []:
        if place.get("level") not in (1, 2) or place.get("id") not in node_xy:
            continue
        attrs = place.get("attrs") if isinstance(place.get("attrs"), dict) else {}
        hits = set()
        for key, value in attrs.items():
            if not isinstance(value, str) or not any(mark in key for mark in CLAIM_KEYS):
                continue
            for names in org_names.values():
                if any(name in value for name in names):
                    hits.add(names[0])
        if hits and place["id"] not in covered:
            report.warn("map",
                        f"地点「{place.get('name')}」({place['id']}) 的归属线索指向"
                        f"「{'/'.join(sorted(hits))}」，但没有 political_regions 覆盖它："
                        "地图不会显示这块势力")


def _audit_terrain(terrain, report, region_ids) -> None:
    """地形骨架：子键、点数、线宽、区域引用与名称长度。"""
    if terrain is not None and not isinstance(terrain, dict):
        report.err("map", "map_layout.terrain 必须是对象")
    if not isinstance(terrain, dict):
        return
    unknown = set(terrain) - TERRAIN_KEYS
    if unknown:
        report.err("map", f"terrain 含未知子键：{sorted(unknown)}")

    def check_points(points, where, minimum):
        if not isinstance(points, list) or len(points) < minimum:
            report.err("map", f"{where} 至少需要 {minimum} 个点")
            return
        for point in points:
            if (not isinstance(point, (list, tuple)) or len(point) != 2
                    or not in_pct(point[0]) or not in_pct(point[1])):
                report.err("map", f"{where} 的坐标必须是 [0–100, 0–100]")
                break

    for collection, poly_key, minimum in (("ridges", "points", 2), ("rivers", "points", 2),
                                          ("lakes", "polygon", 3)):
        items = terrain.get(collection)
        if items is None:
            continue
        if not isinstance(items, list):
            report.err("map", f"terrain.{collection} 必须是 list")
            continue
        for index, item in enumerate(items):
            where = f"terrain.{collection}[{index}]"
            if not isinstance(item, dict):
                report.err("map", f"{where} 条目必须是对象")
                continue
            check_points(item.get(poly_key), f"{where} {poly_key}", minimum)
            width = item.get("width")
            if width is not None and not (is_num(width) and 0 < width <= 6):
                report.err("map", f"{where} width 越界：{width}")
            reference = item.get("region")
            if reference is not None and reference not in region_ids:
                report.err("map", f"{where} region 不存在：{reference}")
            name = item.get("name")
            if name is not None and (not isinstance(name, str) or len(name) > 20):
                report.err("map", f"{where} name 超过 20 字或类型错误：{name}")

    islets = terrain.get("islets")
    if islets is not None and not isinstance(islets, list):
        report.err("map", "terrain.islets 必须是 list")
        islets = []
    else:
        islets = islets or []
    for index, islet in enumerate(islets):
        if (not isinstance(islet, dict) or not in_pct(islet.get("x"))
                or not in_pct(islet.get("y"))):
            report.err("map", f"terrain.islets[{index}] 必须是 {{x,y,r}} 对象且坐标 0–100")
        elif not is_num(islet.get("r")) or islet["r"] <= 0:
            report.err("map", f"terrain.islets[{index}].r 必须是正数")


def _audit_atlas(atlas, report, stats, place_ids, node_places, region_layers,
                 node_layers, asset_ids) -> None:
    """视觉层：标题、印章、指北针、标记、按层标题与贴图。"""
    title = atlas.get("title")
    if title is not None:
        if not isinstance(title, dict):
            report.err("map", "atlas.title 必须是对象")
        else:
            if not title.get("text"):
                report.err("map", "atlas.title.text 不能为空")
            if title.get("direction", "vertical") not in ("vertical", "horizontal"):
                report.err("map", "atlas.title.direction 必须是 vertical/horizontal")
    seal = atlas.get("seal")
    if seal is not None:
        if not isinstance(seal, dict):
            report.err("map", "atlas.seal 必须是对象")
        else:
            char = seal.get("ch")
            if not isinstance(char, str) or len(char) != 1 or char.isspace():
                report.err("map", "atlas.seal.ch 必须是单个非空白字符")
    compass = atlas.get("compass")
    if compass not in (None, False) and not isinstance(compass, dict):
        report.err("map", "atlas.compass 必须是对象或 false")
    if isinstance(compass, dict) and not (in_pct(compass.get("x")) and in_pct(compass.get("y"))):
        report.err("map", "atlas.compass.x/y 必须是 0–100")

    markers = atlas.get("markers", {})
    if markers is not None and not isinstance(markers, dict):
        report.err("map", "atlas.markers 必须是对象")
    elif isinstance(markers, dict):
        for place, kind in markers.items():
            if place not in place_ids:
                report.err("map", f"atlas.markers 指向不存在的 place：{place}")
            if kind not in MARKER_TYPES:
                report.err("map", f"atlas.markers[{place}] 非法类型：{kind}")

    title_by_layer = atlas.get("titleByLayer", {})
    if title_by_layer is not None and not isinstance(title_by_layer, dict):
        report.err("map", "atlas.titleByLayer 必须是对象")
    elif isinstance(title_by_layer, dict):
        known_layers = region_layers | node_layers
        for layer, spec in title_by_layer.items():
            if layer not in known_layers:
                report.warn("map", f"atlas.titleByLayer 的层不在当前节点/区域里：{layer}")
            if not isinstance(spec, dict):
                report.err("map", f"atlas.titleByLayer[{layer}] 必须是对象")

    stamps = atlas.get("stamps", [])
    if stamps is not None and not isinstance(stamps, list):
        report.err("map", "atlas.stamps 必须是数组")
    elif isinstance(stamps, list):
        used_assets = set()
        for index, stamp in enumerate(stamps):
            where = f"atlas.stamps[{index}]"
            if not isinstance(stamp, dict):
                report.err("map", f"{where} 不是对象")
                continue
            asset = stamp.get("asset")
            if asset not in asset_ids:
                report.err("map", f"{where}.asset 不在 manifest 的 web 资产：{asset}")
            else:
                used_assets.add(asset)
            attach = stamp.get("attach")
            if attach:
                if attach not in place_ids:
                    report.err("map", f"{where}.attach 指向不存在的 place：{attach}")
                if attach not in node_places:
                    report.err("map", f"{where}.attach 指向的 place 没有节点，无法定位：{attach}")
            else:
                if not in_pct(stamp.get("x")) or not in_pct(stamp.get("y")):
                    report.err("map", f"{where} 无 attach 时 x/y 必须是 0–100")
            if "w" in stamp and (not is_num(stamp["w"]) or stamp["w"] <= 0 or stamp["w"] > 100):
                report.err("map", f"{where}.w 必须是 (0,100] 的数字")
            if "opacity" in stamp and (not is_num(stamp["opacity"])
                                       or not 0 <= stamp["opacity"] <= 1):
                report.err("map", f"{where}.opacity 必须在 0–1")
            layer = stamp.get("layer")
            if layer and layer not in (region_layers | node_layers):
                report.warn("map", f"{where}.layer 不在当前层集合：{layer}")
        stats["assets_used"] = len(used_assets)

    for key in ("seaTexture", "terrainStamps"):
        if key in atlas and not isinstance(atlas[key], bool):
            report.err("map", f"atlas.{key} 必须是布尔")
    palette = atlas.get("palette")
    if palette is not None and not isinstance(palette, dict):
        report.err("map", "atlas.palette 必须是对象")


def audit_data(data: dict, root: Path) -> dict:
    """审计整份地图数据，返回诊断容器加统计。"""
    report = Report()
    stats: dict = {}

    layout = data.get("map_layout")
    if layout is None:
        report.warn("map", "没有 map_layout：跳过地图规则（地图是可选字段），页面会回退拓扑视图")
        return report.as_result(stats=stats)
    if not isinstance(layout, dict):
        report.err("map", "map_layout 必须是对象")
        return report.as_result(stats=stats)

    if layout.get("mode") != "schematic":
        report.err("map", "map_layout.mode 必须是 schematic")
    if layout.get("canvas") != [100, 100]:
        report.err("map", "map_layout.canvas 必须是 [100,100]")
    note = layout.get("note") or ""
    if (not isinstance(note, str) or len(note) > 120
            or ("示意" not in note and "非经纬度" not in note)):
        report.err("map", "map_layout.note 必须 ≤120 字并含「示意/非经纬度」")

    place_by_id = {place.get("id"): place for place in data.get("places", []) if place.get("id")}
    place_ids = set(place_by_id)
    levels = _place_levels(data)
    regions = layout.get("regions") if isinstance(layout.get("regions"), list) else []
    nodes = layout.get("nodes") if isinstance(layout.get("nodes"), list) else []
    routes = layout.get("routes") if isinstance(layout.get("routes"), list) else []
    atlas = layout.get("atlas") if isinstance(layout.get("atlas"), dict) else {}
    if layout.get("atlas") is not None and not isinstance(layout.get("atlas"), dict):
        report.err("map", "map_layout.atlas 必须是对象")

    asset_ids, _support_ids = atlas_asset_ids(root)
    region_ids, region_layers = _audit_regions(data, regions, report, place_by_id,
                                               levels, asset_ids)
    node_places, node_layers, layer_count = _audit_nodes(nodes, report, place_ids)

    if not nodes:
        if place_ids:
            report.warn("map", "places 有地点但 map_layout.nodes 为空："
                               "页面只会画底纸，先给主要地点写节点")
        else:
            report.warn("map", "places 与 map_layout.nodes 都为空：页面只会画底纸，先补地点和节点")

    political = layout.get("political_regions")
    if political is not None and not isinstance(political, list):
        report.err("map", "map_layout.political_regions 必须是数组")
    elif isinstance(political, list):
        _audit_political(data, political, report, place_by_id, nodes)
        stats["political_regions"] = len(political)

    # 层根不是一级时必须显式标地图层，否则分级会把证据算到上级；
    # 只有一个节点、又没区域的层，多半是把邻国或单点误当成了独立层。
    for layer_id in sorted(region_layers | node_layers):
        place = place_by_id.get(layer_id)
        if not place:
            continue
        level = place.get("level")
        if isinstance(level, int) and level != 1 and not place.get("map_layer"):
            report.warn("map",
                        f"层根「{place.get('name')}」({layer_id}) 是 L{level} 且未标 map_layer："
                        "层计算会上溯到上级，方向/距离证据不会记在这一层")
        if layer_id not in region_layers and layer_count.get(layer_id, 0) == 1:
            report.warn("map",
                        f"层「{place.get('name')}」({layer_id}) 只有 1 个节点且没有区域："
                        "确认它真的是独立地图层，还是应并入上一层")

    _audit_terrain(layout.get("terrain"), report, region_ids)

    for index, route in enumerate(routes):
        where = f"routes[{index}]"
        if not isinstance(route, dict):
            report.err("map", f"{where} 不是对象")
            continue
        if route.get("s") not in place_ids or route.get("t") not in place_ids:
            report.err("map", f"{where}.s/t 必须是已有 places id")
        if route.get("kind") not in ROUTE_KINDS:
            report.err("map", f"{where}.kind 必须是 portal/travel_path/road/river")

    if atlas:
        _audit_atlas(atlas, report, stats, place_ids, node_places,
                     region_layers, node_layers, asset_ids)

    # 主图双尺度：取值校验与提示对默认配置同样生效，所以放在视觉层判断之外。
    _audit_two_scale(data, atlas, nodes, report, stats)

    stats.update({
        "regions": len(regions),
        "land": sum(1 for region in regions
                    if isinstance(region, dict) and region.get("shape") == "land"),
        "sea": sum(1 for region in regions
                   if isinstance(region, dict) and region.get("shape") == "sea"),
        "void": sum(1 for region in regions
                    if isinstance(region, dict) and region.get("shape") == "void"),
        "nodes": len(nodes),
        "routes": len(routes),
        "stamps": len(atlas.get("stamps", []) or []),
        "has_atlas": bool(atlas),
    })
    return report.as_result(stats=stats)
