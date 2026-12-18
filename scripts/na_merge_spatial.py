"""空间数据加载：人工证据化地点、拓扑与方位关系、示意布局。

- 每本书目录下可有空间数据文件，含元信息、地点、空间关系与示意布局；
- 文件不存在时返回空结果，管线仍会在档案顶层写空的空间关系；
- 示意布局缺省时返回空，管线**不写**该键，让视图回退拓扑；
- 本模块只负责读入，标识冲突跳过、父级解析等由管线编排处理。
"""

from __future__ import annotations

import json
from pathlib import Path

SPATIAL_FILE = "spatial.json"


def load_spatial(root):
    """读取书目录下的空间数据文件。

    返回 ``(补充地点, 空间关系, 示意布局)``。文件缺失、损坏或字段缺失时按空处理，
    不抛异常打断合并。
    """
    directory = Path(root)
    target = directory / SPATIAL_FILE
    if not target.is_file():
        return [], [], None

    try:
        doc = json.loads(target.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        print(f"  警告：spatial.json 解析失败（{error}），按无空间数据处理")
        return [], [], None

    places = doc.get("places") or []
    relations = doc.get("spatial_relations") or []
    if not isinstance(places, list) or not isinstance(relations, list):
        print("  警告：spatial.json 字段形态异常，按无空间数据处理")
        return [], [], None

    map_layout = doc.get("map_layout")
    if map_layout is not None and not isinstance(map_layout, dict):
        print("  警告：map_layout 形态异常，按未提供示意坐标处理")
        map_layout = None
    return list(places), list(relations), map_layout
