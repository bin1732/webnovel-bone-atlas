"""单文件 HTML 设定集导出（独立样式、无外部依赖）。

样式表与页面骨架是对外产物的契约：导出物要给作者与读者直接打开看，
换一套写法就等于换了产物。这里按产物原样保留，逻辑与结构独立实现。
"""

from __future__ import annotations

import html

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

CSS = """
:root{--paper:#FAF9F5;--ink:#2B2A26;--ink2:#6B675E;--ink3:#9A9488;--line:#E3DFD5;--crimson:#A6314A;--indigo:#3D6B7D;--gold:#B8925A;--danger:#C0392B;--ok:#5A7A5E}
*{box-sizing:border-box}
body{margin:0;padding:0 0 60px;background:var(--paper);color:var(--ink);font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif;line-height:1.75;font-size:14px}
header{padding:42px 24px 28px;border-bottom:1px solid var(--line)}
h1{font-size:26px;font-weight:500;margin:0;letter-spacing:.02em}
.meta{color:var(--ink2);font-size:12.5px;margin-top:10px}
.wrap{max-width:880px;margin:0 auto;padding:0 24px}
h2{font-size:18px;font-weight:500;margin:38px 0 14px;padding-bottom:8px;border-bottom:1px solid var(--line)}
h3{font-size:15px;font-weight:500;margin:22px 0 6px}
.tag{display:inline-block;font-size:11px;padding:1px 7px;border-radius:3px;background:#F2EFE7;color:var(--ink2);margin-left:6px;vertical-align:middle}
.desc{color:var(--ink2)}
.aliases{font-size:12px;color:var(--ink3)}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(240px,1fr));gap:12px}
.card{border:1px solid var(--line);border-radius:6px;padding:12px 14px;background:#fff}
.card b{font-weight:500}
.card .small{font-size:12px;color:var(--ink3)}
ul{margin:6px 0;padding-left:20px}
li{margin:3px 0}
table{width:100%;border-collapse:collapse;font-size:12.5px;margin:8px 0}
th,td{text-align:left;padding:7px 8px;border-bottom:1px solid var(--line);vertical-align:top}
th{color:var(--ink2);font-weight:400}
.st{font-size:11px;padding:1px 6px;border-radius:3px;white-space:nowrap}
.st.overdue{background:#FBEAE7;color:var(--danger)}
.st.paid{background:#EDF3EE;color:var(--ok)}
.st.planted{background:#F2EFE7;color:var(--ink2)}
.st.dropped{background:#EEE;color:var(--ink3)}
.stats{display:flex;gap:22px;flex-wrap:wrap;margin-top:16px}
.stat{font-size:12px;color:var(--ink2)}
.stat b{display:block;font-size:20px;font-weight:500;color:var(--ink)}
footer{max-width:880px;margin:48px auto 0;padding:16px 24px;border-top:1px solid var(--line);color:var(--ink3);font-size:11.5px}
a{color:var(--crimson);text-decoration:none}
a:hover{text-decoration:underline}
"""


def esc(value) -> str:
    return html.escape(str(value or ""))


def _realm_section(data) -> str | None:
    if not data.get("realms"):
        return None
    family_names = {family.get("id"): family.get("name")
                    for family in data.get("families") or []}
    view_index = data.get("view_index") or {}
    ordered = sorted(data["realms"],
                     key=lambda realm: (view_index.get(realm.get("id"), {}).get("order", 999),
                                        realm.get("name") or ""))
    rows = "".join(
        f"<tr><td>{view_index.get(realm.get('id'), {}).get('order', '')}</td>"
        f"<td>{esc(family_names.get(realm.get('family'), '—'))}</td>"
        f"<td>{esc(realm.get('rank'))}</td><td><b>{esc(realm.get('name'))}</b></td>"
        f"<td>{esc('、'.join(realm.get('stages') or []) or '—')}</td>"
        f"<td>{esc(realm.get('first_ch') or '—')}</td>"
        f"<td class='desc'>{esc(realm.get('desc'))}</td></tr>"
        for realm in ordered)
    return (f"<h2>境界体系</h2><table><tr><th>序</th><th>体系</th><th>层次</th>"
            f"<th>境界</th><th>小阶段</th><th>首现</th><th>说明</th></tr>{rows}</table>")


def _character_cards(data, degree) -> str:
    characters = [entity for entity in data.get("entities") or []
                  if entity.get("type") == "character"]
    cards = []
    for entity in sorted(characters, key=lambda item: (-degree[item["id"]],
                                                       item.get("first_ch") or 0)):
        relations = relations_of(data, entity["id"])
        relation_html = ""
        if relations:
            items = []
            for relation in relations:
                other = relation["t"] if relation["s"] == entity["id"] else relation["s"]
                items.append(f"<li>{esc(name_of(data, other))} — "
                             f"{esc(relation.get('label') or REL_CN.get(relation.get('type'), relation.get('type')))}"
                             f"<span class='aliases'> · ch{relation.get('first_ch', '?')}</span></li>")
            relation_html = (f"<div class='aliases' style='margin-top:8px'>关系 {len(relations)}</div>"
                             f"<ul>{''.join(items)}</ul>")
        realm = realm_line(entity, data)
        realm_html = (f"<div class='small' style='margin-top:6px'>境界：{esc(realm)}</div>"
                      if realm else "")
        aliases = (f"<div class='aliases'>{esc('、'.join(entity.get('aliases') or []))}</div>"
                   if entity.get("aliases") else "")
        cards.append(f"""<div class="card"><b>{esc(entity.get('name'))}</b>
          <span class="tag">{esc(entity.get('group'))}</span>
          {aliases}<div class="small" style="margin-top:6px">{esc(entity.get('desc'))}</div>
          {realm_html}{relation_html}</div>""")
    return f"<h2>人物</h2><div class='grid'>{''.join(cards)}</div>"


def _org_section(data, degree) -> str | None:
    orgs = [entity for entity in data.get("entities") or [] if entity.get("type") == "org"]
    if not orgs:
        return None
    cards = "".join(
        f"<div class='card'><b>{esc(entity.get('name'))}</b>"
        f"<span class='tag'>{esc(entity.get('group'))}</span>"
        f"<div class='small' style='margin-top:6px'>{esc(entity.get('desc'))}</div>"
        f"<div class='aliases'>首次登场 ch{entity.get('first_ch', '?')} · "
        f"关系 {degree[entity['id']]}</div></div>"
        for entity in sorted(orgs, key=lambda item: -degree[item["id"]]))
    return f"<h2>势力</h2><div class='grid'>{cards}</div>"


def _place_section(data) -> str | None:
    if not data.get("places"):
        return None
    rows = "".join(
        f"<tr><td><b>{esc(place.get('name'))}</b></td>"
        f"<td>{esc(next((other.get('name') for other in data['places'] if other.get('id') == place.get('parent')), '—'))}</td>"
        f"<td>{esc(place.get('first_ch') or '—')}</td>"
        f"<td class='desc'>{esc(place.get('desc'))}</td></tr>"
        for place in data["places"])
    return (f"<h2>地点</h2><table><tr><th>地点</th><th>上级</th><th>首现</th>"
            f"<th>说明</th></tr>{rows}</table>")


def _concept_section(data) -> str | None:
    if not data.get("concepts"):
        return None
    rows = "".join(
        f"<tr><td><b>{esc(item.get('name'))}</b></td>"
        f"<td>{esc(KIND_CN.get(item.get('kind'), item.get('kind')))}</td>"
        f"<td>{esc(item.get('first_ch') or '—')}</td><td class='desc'>{esc(item.get('desc'))}"
        + (f"<div class='aliases'>规则：{esc('；'.join(item['rules']))}</div>"
           if item.get("rules") else "")
        + (f"<div class='aliases'>限制：{esc('；'.join(item['limits']))}</div>"
           if item.get("limits") else "")
        + "</td></tr>"
        for item in data["concepts"])
    return (f"<h2>设定</h2><table><tr><th>名称</th><th>类别</th><th>首现</th>"
            f"<th>说明</th></tr>{rows}</table>")


def _foreshadow_section(data) -> str:
    rows = []
    for item, state, span in foresight_rows(data):
        rows.append(f"<tr><td><span class='st {state}'>{STATUS_CN[state]}</span></td>"
                    f"<td>ch{item.get('plant_ch')}</td>"
                    f"<td>{('ch' + str(item['payoff_ch'])) if item.get('payoff_ch') else '—'}</td>"
                    f"<td>{span}</td><td>{esc(item.get('content'))}</td>"
                    f"<td class='aliases'>{esc(item.get('thread'))}</td></tr>")
    return (f"<h2>伏笔台账</h2><div class='aliases'>超期阈值 {data['_thr']} 章"
            f"（按已分析 {data['_live']} 章算）</div>"
            f"<table><tr><th>状态</th><th>埋设</th><th>回收</th><th>跨度</th>"
            f"<th>内容</th><th>线索</th></tr>{''.join(rows)}</table>")


def build_html(data) -> str:
    meta = data["meta"]
    degree = degree_map(data)
    characters = [entity for entity in data.get("entities") or []
                  if entity.get("type") == "character"]
    stats = f"""<div class="stats">
      <div class="stat"><b>{len(characters)}</b>人物</div>
      <div class="stat"><b>{len(data.get('relations') or [])}</b>关系</div>
      <div class="stat"><b>{len(data.get('places') or [])}</b>地点</div>
      <div class="stat"><b>{len(data.get('concepts') or [])}</b>设定</div>
      <div class="stat"><b>{len(data.get('foreshadows') or [])}</b>伏笔</div>
      <div class="stat"><b>{len(data.get('chapters') or [])}</b>已分析章</div>
    </div>"""

    sections = [section for section in (
        _realm_section(data),
        _character_cards(data, degree),
        _org_section(data, degree),
        _place_section(data),
        _concept_section(data),
        _foreshadow_section(data),
    ) if section]

    body = "\n".join(sections)
    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(meta.get('title'))} · 设定集</title>
<style>{CSS}</style></head><body>
<header><div class="wrap"><h1>{esc(meta.get('title'))}</h1>
<div class="meta">{esc(meta_line(data))}</div>{stats}</div></header>
<div class="wrap">{body}</div>
<footer>由 拆书画骨 生成 · schema {esc(meta.get('schema_version'))} · 内容哈希 {esc(meta.get('analyzed_at'))}<br>
原文不在导出物中，引用只保留章号坐标。</footer>
</body></html>"""


def export_single(data, out_dir):
    out = out_dir / "设定集.html"
    out.write_text(build_html(data), encoding="utf-8")
    return out
