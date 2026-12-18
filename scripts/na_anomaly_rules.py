"""读者向疑点索引：把「作品内部可能矛盾、值得考据」的地方做成可复核对象。

三条原则：只标注不给改稿建议；每条必须有原文或章节证据；不确定的用置信度与
读者提示表达，不假装是定论。规则逐条独立执行，单条规则出错不能拖垮整份索引。
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from novel_atlas.foreshadow_rules import threshold

KIND_CN = {
    "foreshadow_unresolved": "伏笔未回收",
    "power_regression": "战力倒退",
    "battle_gap": "越级战斗",
    "knowledge_leak": "认知提前",
    "entity_after_last": "档案退场章疑点",
    "death_reappearance": "死亡后再出现",
    "timeline_conflict": "时间线疑点",
    "item_disconnect": "器物断线",
    "place_conflict": "地点方位冲突",
    "relation_reversal": "关系反转",
    "alias_candidate": "别名候选",
}

SEVERITY_ORDER = {"high": 0, "warning": 1, "info": 2}
DEFAULT_READER_NOTE = "这是基于结构化数据的候选疑点，读者可回到原文自行判断。"
QUOTE_LIMIT = 240

# 属性里的「状态 / 结局 / 生死」是自由文本，只认明确的死因或结局措辞。
# 早期版本用「死 / 亡 / 陨落」这类单字子串，「生死未卜」「誓死效忠」都被判成死亡，
# 而「被某人所杀」「已故」这些常见写法反而认不出来，两头都不准。
DEAD_STATUS_RE = re.compile(
    r"死亡|已死|身死|病死|死于|死了|致死|惨死|战死|猝死|老死"
    r"|咬死|打死|杀死|毒死|饿死|淹死|烧死|冻死|斩首|腰斩|枭首"
    r"|身亡|而亡|亡于|亡故|已故|去世|逝世|离世|过世|阵亡|丧生|殒身|不治"
    r"|坐化|圆寂"
    r"|陨落|陨命|殒命|毙命|丧命|命丧|遇害"
    r"|形神俱灭|神魂俱灭|魂飞魄散|灰飞烟灭|尸骨无存|化灰"
    r"|[为被遭]杀"
    r"|[为被遭][^，。；,;]{0,14}(?:所杀|斩杀|击杀|诛杀|灭杀|围杀|残杀|扼杀|毒杀"
    r"|绞杀|虐杀|坑杀|格杀|截杀|杀死|害死|杀害)"
)
# 明确「没死」或「生死不明」的说法；与死亡措辞同时出现时不按死亡处理。
NOT_DEAD_STATUS_RE = re.compile(
    r"生死未卜|生死不知|生死不明|不知生死|假死|诈死|不死|未死|没死|未遂"
    r"|死里逃生|死逃生天|九死一生|死而复生|起死回生"
)

COORD_RE = re.compile(r"^ch(\d+):p(\d+)")
BARE_COORD_RE = re.compile(r"^ch\d+(?::p\d+)?$")
CH_ONLY_RE = re.compile(r"ch(\d+)")
SINGLE_HAN_RE = re.compile(r"[\u4e00-\u9fff]")
FUTURE_CH_RE = re.compile(r"(?:第\s*(\d+)\s*章|(\d+)\s*章)(?:之后|以后|后)")


def is_dead_status(status: str) -> bool:
    """状态文本是否明确写了死亡；拿不准一律按没死处理。"""
    return bool(DEAD_STATUS_RE.search(status)) and not NOT_DEAD_STATUS_RE.search(status)


def chapter_number(value, default=None):
    """把章号字段收敛成整数；布尔、字符串、小数一律不认。"""
    if isinstance(value, bool):
        return default
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return default


def _coordinate(chapter, quote=None) -> str:
    if quote:
        match = COORD_RE.match(quote.strip())
        if match:
            return f"ch{int(match.group(1))}:p{int(match.group(2))}"
    return f"ch{chapter}" if chapter else "ch?"


def _evidence(chapter, quote, note: str = "", coordinate=None) -> dict:
    """证据对象：优先用显式坐标，否则退回章号；引文必须是可读文本。"""
    coordinate = coordinate or _coordinate(chapter, quote)
    text = (note or "").strip()
    if not text and quote and not BARE_COORD_RE.match(quote.strip()):
        text = quote.strip()
    return {"coordinate": coordinate, "quote": (text or "章节记录")[:QUOTE_LIMIT]}


def _identity(kind: str, *parts) -> str:
    raw = "|".join(str(part) for part in parts)
    return "an_" + kind[:10] + "_" + hashlib.sha1(raw.encode("utf-8")).hexdigest()[:10]


def _emit(out: list[dict], *, kind: str, title: str, detail: str,
          chapter_range, entities, evidence, confidence: str = "medium",
          reader_note: str = "", severity: str = "info", extra: dict | None = None) -> None:
    """没有证据的疑点一律不收：疑点索引的价值在于可回原文核对。"""
    if not evidence:
        return
    item = {
        "id": _identity(kind, title, chapter_range, evidence[0].get("coordinate")),
        "kind": kind,
        "kind_cn": KIND_CN.get(kind, kind),
        "severity": severity,
        "confidence": confidence,
        "title": title,
        "detail": detail,
        "chapter_range": [int(x) for x in chapter_range if isinstance(x, int)],
        "entities": [x for x in entities if x],
        "evidence": evidence,
        "reader_note": reader_note or DEFAULT_READER_NOTE,
        "verified": False,
    }
    if extra:
        item.update(extra)
    out.append(item)


def _chapter_text(chapter: dict) -> str:
    return " ".join(str(chapter.get(key) or "")
                    for key in ("title", "summary", "hook"))


def _first_evidence(relation: dict) -> dict:
    """关系证据是坐标与引文的列表；取第一条，兼容缺证据的关系。"""
    evidence = relation.get("evidence") or []
    return evidence[0] if evidence and isinstance(evidence[0], dict) else {}


def _realm_order(data: dict) -> dict:
    """境界 → (可比域, 层次)。跨域不可比，所以带上域一起比。"""
    out = {}
    for realm in data.get("realms") or []:
        if realm.get("id"):
            out[realm["id"]] = (realm.get("family") or "", realm.get("rank"))
    return out


def _chapters_mentioning(data: dict, names, after: int) -> list[dict]:
    """退场章之后仍点名该实体的章节。"""
    names = [name for name in names
             if name and (len(name) >= 2 or SINGLE_HAN_RE.fullmatch(name))]
    if not names:
        return []
    hits = []
    for chapter in data.get("chapters") or []:
        number = chapter_number(chapter.get("ch"), 0) or 0
        if number <= after:
            continue
        text = _chapter_text(chapter)
        if any(name in text for name in names):
            hits.append(chapter)
    return hits


def rule_foreshadow(data: dict, live: int, limit: int) -> list[dict]:
    """伏笔未回收：只看沉默时长，不看埋了多久。"""
    out = []
    for item in data.get("foreshadows") or []:
        if item.get("status") == "dropped" or item.get("payoff_ch") or item.get("evergreen"):
            continue
        plant = chapter_number(item.get("plant_ch"), 0) or 0
        last = chapter_number(item.get("last_mention_ch")) or plant
        silent = live - last
        if silent <= limit:
            continue
        plant_evidence = item.get("plant_evidence") or {}
        evidence = [_evidence(plant, None,
                              plant_evidence.get("quote") or item.get("content") or "",
                              coordinate=plant_evidence.get("coordinate"))]
        if item.get("last_mention_ch"):
            evidence.append(_evidence(last, item.get("last_mention_quote"),
                                      f"第 {last} 章后未再出现；沉默 {silent} 章"))
        _emit(out, kind="foreshadow_unresolved",
              title=f"{item.get('content', '未命名伏笔')[:28]}：第 {plant} 章埋下，{last} 章后未再提",
              detail=f"沉默 {silent} 章，超过当前阈值 {limit} 章。",
              chapter_range=[plant, last],
              entities=[item.get("id")],
              evidence=evidence,
              confidence="high" if silent > limit * 2 else "medium",
              severity="warning" if item.get("importance", 0) >= 0.7 else "info",
              reader_note="可能是作者有意留白或续作钩子；是否算“坑”由读者判断。",
              extra={"importance": item.get("importance"), "silent_chapters": silent})
    return out


def rule_power_regression(data: dict) -> list[dict]:
    """战力倒退：只在同一可比域内比较，跨域比较是语义错误。"""
    out = []
    order = _realm_order(data)
    names = {realm.get("id"): realm.get("name") for realm in data.get("realms") or []}
    for entity in data.get("entities") or []:
        history = [point for point in (entity.get("power_history") or [])
                   if chapter_number(point.get("ch")) is not None]
        history.sort(key=lambda point: chapter_number(point.get("ch"), 0) or 0)
        previous = None
        for point in history:
            current = order.get(point.get("realm"))
            if current is None:
                continue
            if (previous is not None and current[0] == previous[0][0]
                    and current[1] is not None and previous[0][1] is not None
                    and current[1] < previous[0][1]):
                chapter = chapter_number(point.get("ch"), 0) or 0
                evidence = [
                    _evidence(previous[1], None, f"{previous[2]} · {previous[3]}"),
                    _evidence(chapter, None,
                              f"{point.get('stage') or ''} · {point.get('note') or ''}"),
                ]
                _emit(out, kind="power_regression",
                      title=f"{entity.get('name')}：第 {chapter} 章境界低于前一次记录",
                      detail=f"从 {previous[2]} 降到 "
                             f"{names.get(point.get('realm')) or point.get('realm')}；"
                             "同一体系内的层次出现下降。",
                      chapter_range=[previous[1], chapter],
                      entities=[entity.get("id"), point.get("realm")],
                      evidence=evidence, confidence="high", severity="warning",
                      reader_note="可能是跌境/重修/伪装，也可能是数据抽取错位；需回原文核对。")
            previous = (current, chapter_number(point.get("ch"), 0) or 0,
                        names.get(point.get("realm")) or point.get("realm"),
                        point.get("note") or point.get("stage") or "")
    return out


def rule_battle_gap(data: dict) -> list[dict]:
    """越级战斗：只有两端都是人物且都有战力时间线时，差值才有意义。"""
    out = []
    entities = {entity.get("id"): entity for entity in data.get("entities") or []}
    names = {key: entity.get("name") or key for key, entity in entities.items()}
    for chapter in data.get("chapters") or []:
        for battle in chapter.get("battles") or []:
            gap = chapter_number(battle.get("gap"))
            if gap is None or abs(gap) < 2:
                continue        # 差值未核实时不猜
            left = battle.get("a") or battle.get("s")
            right = battle.get("b") or battle.get("t")
            if not left or not right or left == right:
                continue
            if any((entities.get(x) or {}).get("type") != "character"
                   or not (entities.get(x) or {}).get("power_history")
                   for x in (left, right)):
                continue
            number = chapter_number(chapter.get("ch"), 0) or 0
            _emit(out, kind="battle_gap",
                  title=f"第 {number} 章：{names.get(left, left)} vs "
                        f"{names.get(right, right)}，境界差 {gap:+d}",
                  detail=f"战斗记录显示境界差 {gap:+d}；绝对值 ≥2，属于越级战斗候选。",
                  chapter_range=[number, number], entities=[left, right],
                  evidence=[_evidence(number, None,
                                      battle.get("note") or chapter.get("summary") or "战斗记录")],
                  confidence="high", severity="info",
                  reader_note="越级本身是爽点结构，不等于错误；"
                              "列为疑点是因为缺少前置铺垫时容易崩。",
                  extra={"battle": battle})
    return out


def rule_knowledge(data: dict) -> list[dict]:
    """认知提前：角色比真相揭示更早知情。"""
    out = []
    for item in data.get("knowledge") or []:
        truth = chapter_number(item.get("truth_ch"), 0) or 0
        for known in item.get("known_by") or []:
            chapter = chapter_number(known.get("ch"), 0) or 0
            if truth and chapter and chapter < truth:
                _emit(out, kind="knowledge_leak",
                      title=f"{known.get('entity')} 在第 {chapter} 章知道"
                            f"「{item.get('fact', '')[:24]}」",
                      detail=f"真相章为第 {truth} 章，角色知道章为第 {chapter} 章；"
                             "角色比真相揭示更早知情。",
                      chapter_range=[chapter, truth], entities=[known.get("entity")],
                      evidence=[_evidence(chapter, None, item.get("fact") or "认知记录"),
                                _evidence(truth, None, "真相揭示章")],
                      confidence="medium", severity="info",
                      reader_note="可能是秘密知情者/幕后布局，不必然是穿帮；需结合上下文判断。")
    return out


def rule_entity_after_last(data: dict) -> list[dict]:
    """退场章之后仍被点名。

    退场不等于死亡：只有属性明确写了死亡措辞，才升级成「死亡后再出现」。
    """
    out = []
    for entity in data.get("entities") or []:
        if entity.get("type") not in ("character", "creature"):
            continue
        last = chapter_number(entity.get("last_ch"))
        if last is None:
            continue
        hits = _chapters_mentioning(
            data, [entity.get("name")] + list(entity.get("aliases") or []), last)
        if not hits:
            continue
        hit_chapters = [chapter_number(hit.get("ch")) for hit in hits]
        hit_chapters = [number for number in hit_chapters if number is not None]
        chapter = hits[0]
        suggest = max(hit_chapters) if hit_chapters else None
        attrs = entity.get("attrs") or {}
        status = " ".join(str(attrs.get(key) or "") for key in ("状态", "结局", "生死"))
        dead = is_dead_status(status)
        kind = "death_reappearance" if dead else "entity_after_last"
        hit_number = chapter_number(chapter.get("ch"))
        _emit(out, kind=kind,
              title=(f"{entity.get('name')}：记录已死亡，第 {hit_number} 章仍被点名"
                     if dead else f"{entity.get('name')}：记录最后出场第 {last} 章，后续仍被点名"),
              detail=(f"attrs 标记死亡/退场，但第 {hit_number} 章摘要仍出现该角色名/别名。"
                      if dead else f"第 {hit_number} 章摘要仍出现该角色名/别名；last_ch 可能偏早。")
                     + (f" 建议 last_ch={suggest}（后续仍被点名的最大章）。" if suggest else ""),
              chapter_range=[last, chapter_number(chapter.get("ch"), last) or last],
              entities=[entity.get("id")],
              evidence=[_evidence(last, None, "entities.last_ch"),
                        _evidence(hit_number, None, _chapter_text(chapter)[:180])],
              confidence="medium" if dead else "low",
              severity="warning" if dead else "info",
              reader_note=("可能是回忆/残魂/同名，也可能是死亡记录错误；需回原文确认。"
                           if dead else "这是档案退场章与章节摘要不一致，属于数据疑点，"
                                       "不一定是剧情矛盾。"),
              extra={"suggested_last_ch": suggest})
    return out


def rule_place_conflict(data: dict) -> list[dict]:
    """同一对地点出现相反方位。"""
    out = []
    by_pair = defaultdict(list)
    for relation in data.get("spatial_relations") or []:
        if relation.get("kind") in ("direction", "distance"):
            by_pair[(relation.get("s"), relation.get("t"))].append(relation)
    opposites = {
        "north_of": "south_of", "south_of": "north_of",
        "east_of": "west_of", "west_of": "east_of",
        "northeast_of": "southwest_of", "southwest_of": "northeast_of",
        "northwest_of": "southeast_of", "southeast_of": "northwest_of",
    }
    for (source, target), rows in by_pair.items():
        directions = [row for row in rows if row.get("kind") == "direction"]
        # 同一对地点只报一条：按出现顺序取第一组相反方位。
        # 双重循环会把两个方向各报一次，两条的首条证据不同，去重拦不住。
        hit = None
        for index, first in enumerate(directions):
            for second in directions[index + 1:]:
                if opposites.get(first.get("value")) == second.get("value"):
                    hit = (first, second)
                    break
            if hit:
                break
        if not hit:
            continue
        first, second = hit
        _emit(out, kind="place_conflict",
              title=f"地点方位冲突：{source} ↔ {target}",
              detail=f"同时记录 {first.get('value')} 与 {second.get('value')}；"
                     "同一对地点出现相反方位。",
              chapter_range=[chapter_number(first.get("first_ch"), 0) or 0,
                             chapter_number(second.get("first_ch"), 0) or 0],
              entities=[source, target],
              evidence=[_evidence(chapter_number(first.get("first_ch")),
                                  (first.get("evidence") or {}).get("quote"), "方向 A"),
                        _evidence(chapter_number(second.get("first_ch")),
                                  (second.get("evidence") or {}).get("quote"), "方向 B")],
              confidence="high", severity="warning",
              reader_note="可能来自不同角色/不同时期的说法，先对照两条原文证据。")
    return out


def rule_relation_reversal(data: dict) -> list[dict]:
    """同一对实体同时有同盟与敌对记录。"""
    out = []
    names = {entity.get("id"): entity.get("name") or entity.get("id")
             for entity in data.get("entities") or []}
    pairs = defaultdict(list)
    for relation in data.get("relations") or []:
        if relation.get("type") in ("alliance", "conflict"):
            pairs[tuple(sorted([relation.get("s"), relation.get("t")]))].append(relation)
    for (source, target), rows in pairs.items():
        types = {row.get("type") for row in rows}
        if "alliance" in types and "conflict" in types:
            alliance = next(row for row in rows if row.get("type") == "alliance")
            conflict = next(row for row in rows if row.get("type") == "conflict")
            chapter_a = chapter_number(alliance.get("first_ch"), 0) or 0
            chapter_b = chapter_number(conflict.get("first_ch"), 0) or 0
            low, high = sorted([chapter_a, chapter_b])
            _emit(out, kind="relation_reversal",
                  title=f"关系反转候选：{names.get(source, source)} ↔ "
                        f"{names.get(target, target)} 同时有同盟/敌对",
                  detail="relations 同时记录 alliance 与 conflict；"
                         "若发生在同一时间段，需检查是否有事件支撑。",
                  chapter_range=[low, high],
                  entities=[source, target],
                  evidence=[_evidence(chapter_a, None,
                                      _first_evidence(alliance).get("quote") or "同盟记录",
                                      coordinate=_first_evidence(alliance).get("coordinate")),
                            _evidence(chapter_b, None,
                                      _first_evidence(conflict).get("quote") or "敌对记录",
                                      coordinate=_first_evidence(conflict).get("coordinate"))],
                  confidence="medium", severity="info",
                  reader_note="反目/结盟本身是正常剧情；标出来是提醒核对时间顺序。")
    return out


def rule_alias_candidate(data: dict) -> list[dict]:
    """别名写成了另一个实体的正名，但合并阶段没有归并。"""
    out = []
    by_name = {}
    for entity in data.get("entities") or []:
        by_name[entity.get("name")] = entity
    for entity in data.get("entities") or []:
        for alias in entity.get("aliases") or []:
            if alias in by_name and by_name[alias].get("id") != entity.get("id"):
                other = by_name[alias]
                chapter_a = chapter_number(entity.get("first_ch"), 0) or 0
                chapter_b = chapter_number(other.get("first_ch"), 0) or 0
                low, high = sorted([chapter_a, chapter_b])
                _emit(out, kind="alias_candidate",
                      title=f"别名指向另一个实体：{entity.get('name')} 的别名「{alias}」",
                      detail=f"{alias} 同时是实体 {other.get('id')} 的正名；当前未被 merge 合并。",
                      chapter_range=[low, high],
                      entities=[entity.get("id"), other.get("id")],
                      evidence=[_evidence(chapter_a, None,
                                          f"{entity.get('name')} aliases={alias}")],
                      confidence="low", severity="info",
                      reader_note="可能是同名不同人，也可能是漏归并；不要直接当成同一人。")
    return out


def rule_item_disconnect(data: dict) -> list[dict]:
    """器物首现章没有登记在章节的新登场列表里。"""
    out = []
    registered = Counter()
    for chapter in data.get("chapters") or []:
        for entity_id in chapter.get("new_entities") or []:
            registered[entity_id] += 1
    for entity in data.get("entities") or []:
        if entity.get("type") != "item":
            continue
        if registered.get(entity.get("id")):
            continue
        first = chapter_number(entity.get("first_ch"), 0) or 0
        if first <= 1:
            continue
        _emit(out, kind="item_disconnect",
              title=f"器物 {entity.get('name')} 未登记首现章节",
              detail=f"first_ch={first}，但 chapters.new_entities 中没有该器物。",
              chapter_range=[first, first], entities=[entity.get("id")],
              evidence=[_evidence(first, None, entity.get("desc") or "器物记录")],
              confidence="low", severity="info",
              reader_note="可能是抽取遗漏，不代表作品矛盾。")
    return out


def rule_timeline(data: dict) -> list[dict]:
    """只做可验证的章节顺序冲突：摘要明说「第 N 章之后」且指向未来章。"""
    out = []
    for chapter in data.get("chapters") or []:
        number = chapter_number(chapter.get("ch"), 0) or 0
        text = _chapter_text(chapter)
        for match in FUTURE_CH_RE.finditer(text):
            # 捕获的是字符串，必须自己转成整数再比较。
            target = int(match.group(1) or match.group(2))
            if target and target > number:
                _emit(out, kind="timeline_conflict",
                      title=f"第 {number} 章摘要提前引用第 {target} 章之后的事",
                      detail="当前章摘要出现“第 N 章之后”的表述，可能造成时间线前置泄露。",
                      chapter_range=[number, target], entities=[],
                      evidence=[_evidence(number, None, text[:180])],
                      confidence="low", severity="info",
                      reader_note="可能只是叙述者预叙，不必然是错误。")
                break
    return out


def build_anomalies(data: dict, *, live: int | None = None, generated_at: str = "") -> dict:
    """构建疑点报告。

    生成时间默认取档案里的分析时间而不是当前时间：报告描述的是「分析产物」，
    同一份档案必须得到逐字节相同的结果，否则每次重建都会写进一个新的时间戳，
    产生几百 KB 的假差异。需要「本次生成时间」的调用方可以显式传入。
    """
    meta = data.get("meta") or {}
    analyzed = chapter_number((meta.get("coverage") or {}).get("chapters_done"), 0) or 0
    total = chapter_number(meta.get("chapters"), 0) or 0
    live = (live or analyzed
            or max([chapter_number(chapter.get("ch"), 0) or 0
                    for chapter in data.get("chapters") or []] + [1]))
    limit = threshold(live, total)
    rules = [
        ("foreshadow_unresolved", lambda: rule_foreshadow(data, live, limit)),
        ("power_regression", lambda: rule_power_regression(data)),
        ("battle_gap", lambda: rule_battle_gap(data)),
        ("knowledge_leak", lambda: rule_knowledge(data)),
        ("entity_after_last", lambda: rule_entity_after_last(data)),
        ("place_conflict", lambda: rule_place_conflict(data)),
        ("relation_reversal", lambda: rule_relation_reversal(data)),
        ("alias_candidate", lambda: rule_alias_candidate(data)),
        ("item_disconnect", lambda: rule_item_disconnect(data)),
        ("timeline_conflict", lambda: rule_timeline(data)),
    ]
    found: list[dict] = []
    for name, run in rules:
        try:
            found.extend(run())
        except Exception as error:        # 单条规则失败不能拖垮整份索引
            found.append({
                "id": _identity("rule_error", name, str(error)),
                "kind": "rule_error", "kind_cn": "规则执行失败",
                "severity": "warning", "confidence": "low",
                "title": f"{name} 规则执行失败", "detail": str(error),
                "chapter_range": [], "entities": [], "evidence": [],
                "reader_note": "规则错误，不影响其他疑点。", "verified": False,
                "rule": name,
            })

    # 去重：同类型、同标题、同首条证据。
    seen = set()
    unique = []
    for item in found:
        key = (item.get("kind"), item.get("title"),
               (item.get("evidence") or [{}])[0].get("coordinate"))
        if key in seen:
            continue
        seen.add(key)
        unique.append(item)
    unique.sort(key=lambda item: (SEVERITY_ORDER.get(item.get("severity"), 3),
                                  item.get("chapter_range") or [999999],
                                  item.get("title") or ""))
    counts = Counter(item.get("kind") for item in unique)

    # 短样本下阈值固定为 50 章，最长沉默往往还没到阈值。不写原因就输出干净的 0 条，
    # 会被读成「这本书没问题」。
    disabled_reason = ""
    sample = analyzed or live
    if sample < 100 or live < 100:
        longest_silence = 0
        for item in data.get("foreshadows") or []:
            if item.get("payoff_ch"):
                continue
            last = (chapter_number(item.get("last_mention_ch"), 0)
                    or chapter_number(item.get("plant_ch"), 0) or 0)
            if last:
                longest_silence = max(longest_silence, live - last)
        if limit > longest_silence:
            disabled_reason = (f"样本不足（已分析 {sample} 章）：伏笔超期阈值 {limit} 章 "
                               f"> 最长沉默 {longest_silence} 章，该规则未启用；"
                               "0 条不代表作品没有问题")

    return {
        "version": "1.0",
        "generated_at": generated_at or meta.get("analyzed_at") or "",
        "source_title": meta.get("title"),
        "source_file": meta.get("source_file"),
        "coverage": meta.get("coverage"),
        "threshold": limit,
        "live_ch": live,
        "disabled_reason": disabled_reason,
        "counts": dict(counts),
        "total": len(unique),
        "anomalies": unique,
    }


def write_anomalies(data: dict, out_path, *, live: int | None = None) -> dict:
    """构建并写出疑点索引，返回报告本身。"""
    report = build_anomalies(data, live=live)
    path = Path(out_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def anomaly_known(item: dict, cutoff: int) -> bool:
    """该疑点在「只看到第 cutoff 章」时是否已经成立。

    章号区间或任一证据章晚于 cutoff 就不算已知，避免投影后的页面提前暴露后文。
    """
    span = item.get("chapter_range") or []
    if span and int(span[-1]) > cutoff:
        return False
    for evidence in item.get("evidence") or []:
        if not isinstance(evidence, dict):
            continue
        chapter = evidence.get("ch")
        if not isinstance(chapter, int):
            match = CH_ONLY_RE.match(str(evidence.get("coordinate") or ""))
            chapter = int(match.group(1)) if match else None
        if chapter is not None and chapter > cutoff:
            return False
    return True
