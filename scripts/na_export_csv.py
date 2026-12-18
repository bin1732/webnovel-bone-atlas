"""CSV 导出：伏笔清单与角色表。

伏笔清单是作者改稿时最常对着看的一张表，所以「沉默」与「跨度」两列都要给：
前者是判超期的依据，后者只是埋了多久，两者差很远。
"""

from __future__ import annotations

import csv

from novel_atlas.export.common import STATUS_CN, TYPE_CN, degree_map, foresight_rows


def export_fs(data, out_dir):
    """伏笔清单。"""
    out = out_dir / "伏笔清单.csv"
    live = data["_live"]
    with out.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["id", "内容", "埋设章", "回收章", "最后提及", "沉默", "状态",
                         "跨度", "线索", "重要度", "备注"])
        for item, state, span in foresight_rows(data):
            last = item.get("last_mention_ch")
            silent = "" if item.get("payoff_ch") else (live - (last or item.get("plant_ch") or 0))
            writer.writerow([item.get("id"), item.get("content"), item.get("plant_ch"),
                             item.get("payoff_ch") or "", last or "", silent, STATUS_CN[state],
                             span, item.get("thread") or "", item.get("importance"),
                             item.get("note") or ""])
    return out


def export_csv(data, out_dir):
    """角色表：按关系数从多到少。"""
    out = out_dir / "角色表.csv"
    degree = degree_map(data)
    with out.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["id", "名称", "类型", "阵营", "别名", "首次登场", "最后登场",
                         "关系数", "简介"])
        for entity in sorted(data.get("entities") or [], key=lambda item: -degree[item["id"]]):
            writer.writerow([entity.get("id"), entity.get("name"),
                             TYPE_CN.get(entity.get("type"), entity.get("type")),
                             entity.get("group"), "、".join(entity.get("aliases") or []),
                             entity.get("first_ch"), entity.get("last_ch") or "",
                             degree[entity["id"]],
                             (entity.get("desc") or "").replace("\n", " ")])
    return out
