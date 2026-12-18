"""导出的共享视图模型：加载数据、计算伏笔状态、统计与关系索引。"""

from __future__ import annotations

import statistics
from collections import Counter
from pathlib import Path

from novel_atlas.core.store import ALL_DOMAINS, AtlasStore
from novel_atlas.foreshadow_rules import expected_status, threshold

TYPE_CN = {"character": "人物", "org": "势力", "item": "器物", "creature": "异兽"}
REL_CN = {"kinship": "血亲", "marriage": "婚姻", "romance": "情感", "service": "从属",
          "mentorship": "师承", "alliance": "同盟", "conflict": "敌对", "social": "交游"}
KIND_CN = {"worldview": "世界规则", "golden_finger": "金手指", "technique": "功法",
           "item_grade": "品阶", "organization_rule": "组织制度", "prophecy": "预言"}
STATUS_CN = {"paid": "有回收章", "overdue": "已超期", "planted": "待回收", "dropped": "已放弃"}
STATUS_ORDER = {"overdue": 0, "planted": 1, "paid": 2, "dropped": 3}


def load(root):
    """读档案并补上导出要用的两个派生量：已分析到的章与超期阈值。"""
    data = AtlasStore(Path(root), needs=ALL_DOMAINS).data
    meta = data.get("meta") or {}
    live = max((chapter.get("ch") or 0 for chapter in data.get("chapters") or []), default=0)
    data["_live"] = live
    data["_thr"] = threshold(live, meta.get("chapters") or 0)
    return data


def status_of(item, live, limit):
    return expected_status(item, live, limit)


def foresight_rows(data):
    """伏笔行：``(记录, 状态, 跨度)``，按状态、跨度、重要度排序。"""
    rows = []
    for item in data.get("foreshadows") or []:
        state = status_of(item, data["_live"], data["_thr"])
        end = item.get("payoff_ch") or data["_live"]
        span = max(0, end - (item.get("plant_ch") or 0))
        rows.append((item, state, span))
    rows.sort(key=lambda row: (STATUS_ORDER[row[1]], -row[2], -row[0].get("importance", 0)))
    return rows


def degree_map(data):
    """每个实体的关系条数。"""
    degree = Counter()
    for relation in data.get("relations") or []:
        degree[relation.get("s")] += 1
        degree[relation.get("t")] += 1
    return degree


def relations_of(data, entity_id):
    return [relation for relation in data.get("relations") or []
            if relation.get("s") == entity_id or relation.get("t") == entity_id]


def name_of(data, entity_id):
    for entity in data.get("entities") or []:
        if entity.get("id") == entity_id:
            return entity.get("name")
    return entity_id


def realm_line(entity, data=None):
    """战力时间线的一行文字。"""
    history = entity.get("power_history") or []
    if not history:
        return ""
    names = {realm.get("id"): realm.get("name") for realm in (data or {}).get("realms") or []}
    parts = []
    for point in history:
        label = point.get("stage") or ""
        realm = names.get(point.get("realm"), point.get("realm") or "")
        parts.append(f"第 {point.get('ch')} 章 {realm}{label}".strip())
    return " → ".join(parts)


def hook_rate(data):
    chapters = data.get("chapters") or []
    return sum(1 for chapter in chapters if chapter.get("hook")) / len(chapters) if chapters else 0


def thrill_gap(data):
    chapters = [chapter for chapter in data.get("chapters") or []
                if chapter.get("emotion") == "爽"]
    gaps = [right["ch"] - left["ch"] for left, right in zip(chapters, chapters[1:])]
    return statistics.median(gaps) if gaps else None


def meta_line(data):
    """书身份一行：作者、字数、章数、题材、平台。"""
    meta = data["meta"]
    done = len(data.get("chapters") or [])
    total = meta.get("chapters", 0)
    chars = int(meta.get("chars") or 0)
    full_chars = int(meta.get("chars_full") or chars)
    chapter_bit = f"{total} 章" if not done or done >= total else f"已分析 {done} / {total} 章"
    if done < total:
        chars_bit = (f"已分析 {chars:,} 字 / 全书 {full_chars:,} 字"
                     if full_chars > chars else f"已分析 {chars:,} 字")
    else:
        chars_bit = f"{full_chars:,} 字"
    bits = [meta.get("author"), chars_bit, chapter_bit, meta.get("genre"), meta.get("platform")]
    return " · ".join(str(bit) for bit in bits if bit)
