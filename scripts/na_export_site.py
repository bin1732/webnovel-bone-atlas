"""多页静态站导出（可直接挂静态托管）。"""

from __future__ import annotations

from novel_atlas.export.common import (
    KIND_CN,
    REL_CN,
    STATUS_CN,
    degree_map,
    foresight_rows,
    meta_line,
    name_of,
    relations_of,
    realm_line,
)
from novel_atlas.export.html import CSS, esc


def page(title, body, up: str = ".") -> str:
    """站点的一页：样式表外链，页脚回总览。"""
    return f"""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>{esc(title)}</title>
<link rel="stylesheet" href="{up}/style.css"></head><body>
<header><div class="wrap"><h1>{esc(title)}</h1></div></header>
<div class="wrap">{body}</div>
<footer>由 拆书画骨 生成 · <a href="{up}/index.html">返回总览</a></footer></body></html>"""


def _index_body(data, degree) -> str:
    characters = [entity for entity in data.get("entities") or []
                  if entity.get("type") == "character"]
    groups: dict = {}
    for entity in characters:
        groups.setdefault(entity.get("group") or "其他", []).append(entity)

    cards = []
    for group, items in sorted(groups.items(), key=lambda pair: -len(pair[1])):
        inner = "".join(
            f"<a class='card' href='character/{esc(entity['id'])}.html'>"
            f"<b>{esc(entity.get('name'))}</b>"
            f"<div class='small'>{esc(entity.get('desc'))[:40]}</div></a>"
            for entity in sorted(items, key=lambda item: -degree[item["id"]]))
        cards.append(f"<h2>{esc(group)}（{len(items)}）</h2><div class='grid'>{inner}</div>")

    foreshadow_rows = "".join(
        f"<tr><td><span class='st {state}'>{STATUS_CN[state]}</span></td>"
        f"<td>ch{item.get('plant_ch')}</td>"
        f"<td>{('ch' + str(item['payoff_ch'])) if item.get('payoff_ch') else '—'}</td>"
        f"<td>{esc(item.get('content'))}</td></tr>"
        for item, state, _span in foresight_rows(data))
    return (f"<div class='meta'>{esc(meta_line(data))}</div>"
            f"<h2>伏笔台账</h2><table><tr><th>状态</th><th>埋设</th><th>回收</th><th>内容</th></tr>"
            f"{foreshadow_rows}</table>" + "".join(cards))


def _entity_body(data, entity) -> str:
    relations = relations_of(data, entity["id"])
    relation_html = ""
    if relations:
        items = "".join(
            f"<li><a href='../character/{esc(relation['t'] if relation['s'] == entity['id'] else relation['s'])}.html'>"
            f"{esc(name_of(data, relation['t'] if relation['s'] == entity['id'] else relation['s']))}</a> — "
            f"{esc(relation.get('label') or REL_CN.get(relation.get('type'), relation.get('type')))}"
            f" · ch{relation.get('first_ch', '?')}</li>"
            for relation in relations)
        relation_html = f"<h2>关系</h2><ul>{items}</ul>"
    realm = realm_line(entity, data)
    realm_html = f"<h2>境界</h2><p>{esc(realm)}</p>" if realm else ""
    attrs = ""
    if entity.get("attrs"):
        attrs = "<h2>档案</h2><ul>" + "".join(
            f"<li>{esc(key)} · {esc(value)}</li>" for key, value in entity["attrs"].items()) + "</ul>"
    aliases = (' · 别名：' + esc('、'.join(entity['aliases']))) if entity.get("aliases") else ""
    return (f"<p class='meta'>{esc(entity.get('group'))} · 第 {entity.get('first_ch', '?')} 章登场"
            f"{aliases}</p>"
            f"<p class='desc'>{esc(entity.get('desc'))}</p>{realm_html}{attrs}{relation_html}")


def export_site(data, out_dir):
    site = out_dir / "site"
    (site / "character").mkdir(parents=True, exist_ok=True)
    (site / "place").mkdir(parents=True, exist_ok=True)
    (site / "concept").mkdir(parents=True, exist_ok=True)
    (site / "style.css").write_text(CSS, encoding="utf-8")

    meta = data["meta"]
    degree = degree_map(data)
    (site / "index.html").write_text(
        page(meta.get("title"), _index_body(data, degree), up="."), encoding="utf-8")

    for entity in data.get("entities") or []:
        if entity.get("type") not in ("character", "org"):
            continue
        (site / "character" / f"{entity['id']}.html").write_text(
            page(entity.get("name"), _entity_body(data, entity), up=".."), encoding="utf-8")

    for place in data.get("places") or []:
        parent = next((other.get("name") for other in data["places"]
                       if other.get("id") == place.get("parent")), None)
        body = (f"<p class='meta'>{esc('上级：' + parent) if parent else ''}"
                f" · 第 {place.get('first_ch', '?')} 章</p>"
                f"<p class='desc'>{esc(place.get('desc'))}</p>")
        (site / "place" / f"{place['id']}.html").write_text(
            page(place.get("name"), body, up=".."), encoding="utf-8")

    for item in data.get("concepts") or []:
        rules = (f"<h2>规则</h2><ul>{''.join(f'<li>{esc(value)}</li>' for value in item.get('rules') or [])}</ul>"
                 if item.get("rules") else "")
        limits = (f"<h2>限制</h2><ul>{''.join(f'<li>{esc(value)}</li>' for value in item.get('limits') or [])}</ul>"
                  if item.get("limits") else "")
        body = (f"<p class='meta'>{esc(KIND_CN.get(item.get('kind'), item.get('kind')))}"
                f" · 第 {item.get('first_ch', '?')} 章</p>"
                f"<p class='desc'>{esc(item.get('desc'))}</p>{rules}{limits}")
        (site / "concept" / f"{item['id']}.html").write_text(
            page(item.get("name"), body, up=".."), encoding="utf-8")

    return site
