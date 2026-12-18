"""Markdown 设定集导出。"""

from __future__ import annotations

from novel_atlas.export.common import (
    KIND_CN,
    REL_CN,
    STATUS_CN,
    degree_map,
    foresight_rows,
    hook_rate,
    meta_line,
    name_of,
    relations_of,
    realm_line,
    thrill_gap,
)


def md_table(headers, rows):
    """Markdown 表格；单元格里的竖线与换行必须转义，否则整张表会错位。"""
    def cell(value):
        return str(value).replace("|", "\\|").replace("\n", " ")

    lines = ["| " + " | ".join(headers) + " |",
             "|" + "|".join("---" for _ in headers) + "|"]
    for row in rows:
        lines.append("| " + " | ".join(cell(value) for value in row) + " |")
    return "\n".join(lines)


def build_markdown(data) -> str:
    meta = data["meta"]
    degree = degree_map(data)
    out = [f"# {meta.get('title', '?')} · 设定集", "",
           f"> {meta_line(data)}", "",
           f"> 由 拆书画骨 生成 · schema {meta.get('schema_version')} · "
           f"内容哈希 {meta.get('analyzed_at', '')}", ""]

    out += ["## 总览", "",
            f"- 实体 {len(data.get('entities') or [])}（人物 "
            f"{sum(1 for entity in data.get('entities') or [] if entity.get('type') == 'character')}）",
            f"- 关系 {len(data.get('relations') or [])} · 地点 {len(data.get('places') or [])}"
            f" · 设定 {len(data.get('concepts') or [])}",
            f"- 已分析 {len(data.get('chapters') or [])} 章 · "
            f"伏笔 {len(data.get('foreshadows') or [])} 条", ""]

    if data.get("realms"):
        family_names = {family.get("id"): family.get("name")
                        for family in data.get("families") or []}
        view_index = data.get("view_index") or {}
        ordered = sorted(data["realms"],
                         key=lambda realm: (view_index.get(realm.get("id"), {}).get("order", 999),
                                            realm.get("name") or ""))
        out += ["## 境界体系", "",
                md_table(["序", "体系", "层次", "境界", "小阶段", "首现", "说明"],
                         [[view_index.get(realm.get("id"), {}).get("order", ""),
                           family_names.get(realm.get("family"), "—"), realm.get("rank"),
                           realm.get("name"), "、".join(realm.get("stages") or []) or "—",
                           realm.get("first_ch") or "—", realm.get("desc") or ""]
                          for realm in ordered]), ""]

    characters = [entity for entity in data.get("entities") or []
                  if entity.get("type") == "character"]
    out += ["## 人物", ""]
    for entity in sorted(characters, key=lambda item: (-degree[item["id"]],
                                                       item.get("first_ch") or 0)):
        out += [f"### {entity.get('name')}　<span style=\"color:#8A8578;font-size:12px\">"
                f"{entity.get('group')} · 第 {entity.get('first_ch', '?')} 章登场</span>", ""]
        if entity.get("aliases"):
            out += [f"别名：{'、'.join(entity['aliases'])}", ""]
        if entity.get("desc"):
            out += [entity["desc"], ""]
        line = realm_line(entity, data)
        if line:
            out += [f"**境界**：{line}", ""]
        relations = relations_of(data, entity["id"])
        if relations:
            out += ["**关系**", ""]
            for relation in relations:
                other = relation["t"] if relation["s"] == entity["id"] else relation["s"]
                out.append(f"- {name_of(data, other)} — "
                           f"{relation.get('label') or REL_CN.get(relation.get('type'), relation.get('type'))}"
                           f"（{REL_CN.get(relation.get('type'), relation.get('type'))}）"
                           f"· 第 {relation.get('first_ch', '?')} 章")
            out.append("")
        if entity.get("attrs"):
            out += ["**档案**：" + " / ".join(f"{key} · {value}"
                                             for key, value in entity["attrs"].items()), ""]

    orgs = [entity for entity in data.get("entities") or [] if entity.get("type") == "org"]
    if orgs:
        out += ["## 势力", ""]
        for entity in sorted(orgs, key=lambda item: -degree[item["id"]]):
            out += [f"### {entity.get('name')}", "",
                    f"{entity.get('desc') or ''}", "",
                    f"- 阵营：{entity.get('group')} · 首次登场：第 {entity.get('first_ch', '?')} 章"
                    f" · 关系数：{degree[entity['id']]}", ""]

    if data.get("places"):
        out += ["## 地点", "",
                md_table(["地点", "上级", "首现", "说明"],
                         [[place.get("name"),
                           next((other.get("name") for other in data["places"]
                                 if other.get("id") == place.get("parent")), "—"),
                           place.get("first_ch") or "—", place.get("desc") or ""]
                          for place in data["places"]]), ""]

    if data.get("concepts"):
        out += ["## 设定", ""]
        grouped = ((kind, [item for item in data["concepts"] if item.get("kind") == kind])
                   for kind in {item.get("kind") for item in data["concepts"]})
        for kind, items in sorted(grouped, key=lambda pair: KIND_CN.get(pair[0], pair[0])):
            out += [f"### {KIND_CN.get(kind, kind)}", ""]
            for item in items:
                out.append(f"- **{item.get('name')}**（第 {item.get('first_ch', '?')} 章）："
                           f"{item.get('desc') or ''}")
                if item.get("rules"):
                    out.append(f"  - 规则：{'；'.join(item['rules'])}")
                if item.get("limits"):
                    out.append(f"  - 限制：{'；'.join(item['limits'])}")
            out.append("")

    rows = foresight_rows(data)
    out += ["## 伏笔台账", "",
            f"> 超期阈值 {data['_thr']} 章（按已分析 {data['_live']} 章算）", "",
            md_table(["状态", "埋设", "回收", "跨度", "内容", "线索"],
                     [[STATUS_CN[state], item.get("plant_ch"), item.get("payoff_ch") or "—",
                       span, item.get("content"), item.get("thread") or ""]
                      for item, state, span in rows]), ""]

    chapters = data.get("chapters") or []
    out += ["## 节奏", "",
            f"- 章末钩子率 {hook_rate(data):.0%}",
            f"- 爽点间隔 {thrill_gap(data) if thrill_gap(data) is not None else '—'} 章",
            f"- 平均章字数 "
            f"{sum(chapter.get('words', 0) for chapter in chapters) / max(len(chapters), 1):.0f}", ""]
    return "\n".join(out)


def export_md(data, out_dir):
    out = out_dir / "设定集.md"
    out.write_text(build_markdown(data), encoding="utf-8")
    return out
