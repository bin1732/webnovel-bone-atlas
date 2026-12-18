"""联网线索：生成问题清单、校验线索、汇总报告。

外部线索只是参考，不是原文证据；本模块绝不修改档案。
只允许核验非剧情字段（别名、类型、上级、术语、写法），
死亡、退场、结局、伏笔回收、战力终值一律不看，避免把外部资料的剧透带进档案。
"""

from __future__ import annotations

import json
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from novel_atlas.core.book import read_json

WEB_ALLOWED_FIELDS = {"aliases", "type", "parent", "terminology", "spelling"}
WEB_RISK_LEVELS = {"none", "low", "medium", "high"}
WEB_POLICY = {
    "allowed_fields": sorted(WEB_ALLOWED_FIELDS),
    "blocked": "死亡、退场、结局、伏笔回收、战力终值等剧情字段",
    "evidence_rule": "外部线索不是原文证据，禁止自动写入 atlas/",
    "source_rule": "每条线索至少 1 个 http(s) 来源，并带 retrieved_at",
    "spoiler_rule": "spoiler_risk=high 的线索会被隔离，不进入可参考区",
}

WEB_LEADS_SCHEMA = {
    "version": "1.0",
    "title": "书名",
    "searched_at": "2026-11-28T00:00:00+00:00",
    "leads": [{
        "id": "wl_001",
        "field": "aliases",
        "target_id": "e_xxx",
        "claim": "外部资料怎么说（只写非剧情信息）",
        "sources": [{"url": "https://example.com/wiki", "title": "站点名",
                     "retrieved_at": "2026-11-28"}],
        "confidence": "low",
        "spoiler_risk": "none",
        "suggestion": "建议人工核对第 N 章的写法，再决定是否补 alias",
    }],
}

CLAIM_LIMIT = 600
URL_RE = re.compile(r"^https?://")
DEFAULT_PLAN_LIMIT = 24


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _index_records(data: dict) -> dict:
    """``{标识: (切片名, 记录)}``，覆盖四类带标识的对象。"""
    index = {}
    for key in ("entities", "places", "concepts", "foreshadows"):
        for item in data.get(key) or []:
            identifier = item.get("id")
            if identifier:
                index[identifier] = (key, item)
    return index


def _relation_degree(data: dict) -> Counter:
    degree = Counter()
    for relation in data.get("relations") or []:
        if relation.get("s"):
            degree[relation["s"]] += 1
        if relation.get("t"):
            degree[relation["t"]] += 1
    return degree


def build_web_questions(data: dict, anomalies=None, limit: int = DEFAULT_PLAN_LIMIT) -> list[dict]:
    """从数据缺口生成「值得联网核对」的问题，只碰非剧情字段。"""
    title = (data.get("meta") or {}).get("title") or "这本书"
    index = _index_records(data)
    degree = _relation_degree(data)
    out: list[dict] = []
    seen: set = set()

    def add(field: str, target_id: str, question: str, query: str, why: str,
            risk: str = "none", related=None) -> None:
        if target_id in seen or len(out) >= limit:
            return
        record = index.get(target_id)
        if not record:
            return
        seen.add(target_id)
        out.append({
            "id": f"wq_{len(out) + 1:03d}",
            "field": field,
            "target": {"kind": record[0], "id": target_id,
                       "name": record[1].get("name") or record[1].get("content") or target_id},
            "related": related or [],
            "question": question,
            "search_query": query,
            "why": why,
            "spoiler_risk": risk,
        })

    # 高连接但没有别名的角色与势力：别名缺失会直接影响搜索与合并。
    candidates = [entity for entity in data.get("entities") or []
                  if entity.get("type") in ("character", "org")
                  and not (entity.get("aliases") or [])]
    # 人物优先：势力别名对搜索的帮助通常小于人物称号。
    candidates.sort(key=lambda entity: (0 if entity.get("type") == "character" else 1,
                                        -degree.get(entity["id"], 0),
                                        entity.get("first_ch") or 99999,
                                        entity.get("name") or ""))
    for entity in candidates[:8]:
        add("aliases", entity["id"],
            f"《{title}》里的「{entity['name']}」在通行资料中还有哪些别名/称号？档案目前没有记录。",
            f"{title} {entity['name']} 别名 称号",
            "关系多但别名缺失，会漏搜、漏合并",
            "none")

    # 已有的低置信别名候选：让外部资料帮忙确认是不是同一个对象。
    for item in anomalies or []:
        if item.get("kind") != "alias_candidate" or len(out) >= limit:
            continue
        ids = [value for value in (item.get("entities") or []) if value in index]
        if len(ids) < 2:
            continue
        names = [index[value][1].get("name") for value in ids]
        add("aliases", ids[0],
            f"《{title}》里 {' / '.join(names)} 是不是同一角色或势力？"
            "规则引擎只是候选，需要外部资料旁证。",
            f"{title} {' '.join(names)} 是同一人吗",
            "低置信别名候选，误合并会污染关系网",
            "low", related=names[1:])

    # 无归属的根地点：只问早期出现的，避免外部资料带出后期版图变化。
    roots = [place for place in data.get("places") or []
             if not place.get("parent")
             and not any(key in (place.get("attrs") or {})
                         for key in ("所属", "门派", "势力", "所属势力"))]
    roots.sort(key=lambda place: (place.get("first_ch") or 99999, place.get("name") or ""))
    for place in roots[:6]:
        if (place.get("first_ch") or 99999) > 120:
            continue
        add("parent", place["id"],
            f"《{title}》第 {place.get('first_ch')} 章出现的「{place['name']}」"
            "属于哪个势力或上级地区？档案里没有归属。",
            f"{title} {place['name']} 属于 势力",
            "根地点没有归属，版图会留缺口",
            "low")

    # 术语归类：只挑功法与品阶两类，确认不是把法宝写成功法。
    concepts = [item for item in data.get("concepts") or []
                if item.get("kind") in ("technique", "item_grade")]
    concepts.sort(key=lambda item: (item.get("first_ch") or 99999, item.get("name") or ""))
    for item in concepts[:6]:
        label = "功法" if item.get("kind") == "technique" else "法宝/丹药/材料"
        add("terminology", item["id"],
            f"《{title}》里的「{item['name']}」在通行资料里算{label}吗？"
            f"档案当前归类是 {item.get('kind')}。",
            f"{title} {item['name']} 功法 法宝",
            "术语归类错了会影响百科与战力体系",
            "low")

    return out


def cmd_web_plan(data: dict, anomalies: list[dict], review_dir: Path,
                 limit: int) -> tuple[int, dict]:
    """生成问题清单与说明文档。"""
    title = (data.get("meta") or {}).get("title") or "这本书"
    questions = build_web_questions(data, anomalies, limit)
    review_dir.mkdir(parents=True, exist_ok=True)
    plan = {
        "version": "1.0",
        "title": title,
        "generated_at": _now(),
        "policy": WEB_POLICY,
        "leads_schema": WEB_LEADS_SCHEMA,
        "questions": questions,
    }
    json_path = review_dir / "web-questions.json"
    json_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n",
                         encoding="utf-8")

    rows = "\n".join(
        f"| {q['id']} | {q['target']['name']} | {q['field']} | {q['question']} | "
        f"`{q['search_query']}` | {q['spoiler_risk']} |"
        for q in questions) or "| — | — | — | 没有需要外部核对的字段 | — | — |"
    md = f"""# 《{title}》联网核对清单

> 这是**外部线索**清单，不是原文证据，也不会自动写入 `atlas/`。
> 只核验非剧情字段：{', '.join(WEB_POLICY['allowed_fields'])}；禁止核验：{WEB_POLICY['blocked']}。
> 网页资料容易剧透，搜索时只看词条首段，不要把结局、死亡、伏笔回收写进线索。

- 生成时间：{plan['generated_at']}
- 问题数：{len(questions)}（上限 {limit}）
- 下一步：逐条搜索后写入 `{review_dir.as_posix()}/web-leads.json`（schema 见 `web-questions.json` 的 `leads_schema`），
  再运行 `audit.py --book <书目录> web-report --leads ...` 汇总。

| # | 目标 | 字段 | 问题 | 建议检索词 | 剧透风险 |
|---|---|---|---|---|---|
{rows}
"""
    md_path = review_dir / "web-questions.md"
    md_path.write_text(md, encoding="utf-8")

    print(f"标题      {title}")
    print(f"问题      {len(questions)} 条（上限 {limit}）")
    print(f"清单      {json_path}")
    print(f"说明      {md_path}")
    print("下一步    由 agent 联网搜索，写 review/web-leads.json，再跑 web-report 汇总")
    payload = {
        "title": title,
        "questions_total": len(questions),
        "limit": limit,
        "questions": [{
            "id": q.get("id"),
            "target_id": (q.get("target") or {}).get("id"),
            "target_name": (q.get("target") or {}).get("name"),
            "field": q.get("field"),
            "question": q.get("question"),
            "search_query": q.get("search_query"),
            "spoiler_risk": q.get("spoiler_risk"),
        } for q in questions],
        "plan_file": str(json_path),
        "explain_file": str(md_path),
    }
    return 0, payload


def _valid_time(value) -> bool:
    if not isinstance(value, str) or not value.strip():
        return False
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
        return True
    except ValueError:
        return False


def validate_web_leads(data: dict, payload: dict) -> tuple[list[dict], list[dict]]:
    """校验外部线索：来源、目标、字段、剧透风险。返回 ``(可参考, 已隔离)``。"""
    index = _index_records(data)
    accepted, rejected = [], []
    for position, lead in enumerate(payload.get("leads") or [], 1):
        lead_id = lead.get("id") or f"wl_{position:03d}"
        errors: list[str] = []
        field = str(lead.get("field") or "")
        if field not in WEB_ALLOWED_FIELDS:
            errors.append(f"字段 {field or '（空）'} 不在允许列表 {sorted(WEB_ALLOWED_FIELDS)}")
        target_id = str(lead.get("target_id") or "")
        if target_id not in index:
            errors.append(f"目标 {target_id or '（空）'} 不在 atlas 对应切片里")
        claim = str(lead.get("claim") or "").strip()
        if not claim:
            errors.append("缺少 claim（外部资料的说法）")
        elif len(claim) > CLAIM_LIMIT:
            errors.append(f"claim 超过 {CLAIM_LIMIT} 字，像是整段复制，请压缩")
        sources = lead.get("sources") or []
        if not isinstance(sources, list) or not sources:
            errors.append("至少需要 1 个来源")
            sources = []
        for source in sources:
            if not isinstance(source, dict):
                errors.append("来源必须是对象")
                continue
            url = str(source.get("url") or "")
            if not URL_RE.match(url):
                errors.append(f"来源 URL 不合法：{url or '（空）'}")
            if not _valid_time(source.get("retrieved_at")):
                errors.append("来源缺少合法的 retrieved_at（ISO 日期）")
        risk = str(lead.get("spoiler_risk") or "none").lower()
        if risk not in WEB_RISK_LEVELS:
            errors.append(f"spoiler_risk 不合法：{risk}")
        elif risk == "high":
            errors.append("剧透风险 high，按规则隔离")
        if errors:
            rejected.append({"id": lead_id, "target_id": target_id, "errors": errors})
        else:
            accepted.append(lead)
    return accepted, rejected


def cmd_web_report(data: dict, leads_path: Path, review_dir: Path) -> tuple[int, dict]:
    """校验线索并汇总成 markdown。"""
    if not leads_path.exists():
        raise SystemExit(f"找不到外部线索文件：{leads_path}\n"
                         "先跑 web-plan 生成问题清单，再由 agent 联网补全。")
    payload = read_json(leads_path)
    accepted, rejected = validate_web_leads(data, payload)
    title = (data.get("meta") or {}).get("title") or payload.get("title") or "这本书"
    index = _index_records(data)

    def render(lead: dict) -> str:
        target = lead.get("target_id")
        record = index.get(target)
        target_name = (record[1].get("name") if record else "") or str(target)
        sources = "\n".join(
            f"    - [{source.get('title') or source.get('url')}]({source.get('url')})"
            f" · {source.get('retrieved_at')}"
            for source in lead.get("sources") or [])
        lines = [f"- **[{lead.get('field')}] {target_name}**（`{target}` · "
                 f"{lead.get('confidence') or 'low'} · "
                 f"剧透 {lead.get('spoiler_risk') or 'none'}）",
                 f"  - 外部说法：{lead.get('claim')}"]
        if lead.get("suggestion"):
            lines.append(f"  - 建议：{lead.get('suggestion')}")
        lines.append("  - 来源：\n" + sources)
        return "\n".join(lines)

    body = "\n\n".join(render(lead) for lead in accepted) or "（没有可参考的线索）"
    blocked = "\n".join(
        f"- {row['id']} → {row['target_id'] or '?'}：{'；'.join(row['errors'])}"
        for row in rejected) or "（无）"
    md = f"""# 《{title}》外部线索（联网核对）

> **这些是外部资料的说法，不是原文证据；不会自动写入 `atlas/`。**
> 确认后请手工改批次与书目录源文件（别名/归属/术语），再跑 `merge.py` 与 `validate.py`。
> 本报告只覆盖非剧情字段：{', '.join(WEB_POLICY['allowed_fields'])}。

- 生成时间：{_now()}
- 线索：{len(accepted)} 条可参考 · {len(rejected)} 条已隔离
- 原始文件：`{leads_path.name}`

## 可参考（仍需人工核对）

{body}

## 已隔离（剧透风险 / 字段违规 / 来源不全）

{blocked}
"""
    review_dir.mkdir(parents=True, exist_ok=True)
    target = review_dir / "web-leads.md"
    target.write_text(md, encoding="utf-8")

    print(f"标题      {title}")
    print(f"线索      {len(accepted)} 条可参考 · {len(rejected)} 条已隔离")
    print(f"报告      {target}")
    print("提醒      外部线索不是原文证据；确认后手工改批次，再跑 merge 与 validate")
    payload = {
        "title": title,
        "accepted": len(accepted),
        "rejected": len(rejected),
        "leads": [{
            "id": lead.get("id"),
            "field": lead.get("field"),
            "target_id": lead.get("target_id"),
            "confidence": lead.get("confidence") or "low",
            "spoiler_risk": lead.get("spoiler_risk") or "none",
            "claim": lead.get("claim"),
        } for lead in accepted],
        # 被隔离的条目原样带出，程序才知道「为什么没用上」。
        "blocked": rejected,
        "report_file": str(target),
    }
    return 0, payload
