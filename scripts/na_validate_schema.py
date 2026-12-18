"""结构与字段契约：顶层字段、元信息、标识唯一、枚举、区间、章节覆盖、伏笔、卷。

这些规则只看条目自身的形状与取值，不解析跨集合引用；引用在引用域，
地理层级与地图在地点域，境界体系在境界域。
"""

from __future__ import annotations

from collections import Counter

from novel_atlas.core.enums import (
    CONCEPT_KINDS,
    EMOTIONS,
    ENTITY_TYPES,
    HOOK_TYPES,
    RELATION_TYPES,
)
from novel_atlas.foreshadow_rules import expected_status, threshold
from novel_atlas.validate.common import num

FORESHADOW_STATUS = {"planted", "paid", "overdue", "dropped"}

# 回收期视角的措辞：出现在简介或伏笔描述里，页面无法按章改写文本，等于剧透。
SPOILER_MARKS = ("后来", "后被", "最终", "结局", "其实是", "真相是")

TOP_LEVEL = ("meta", "volumes", "realms", "entities", "relations",
             "chapters", "foreshadows", "knowledge", "places", "concepts")

ID_PREFIX = {"entities": "e_", "places": "p_", "concepts": "c_",
             "realms": "r_", "foreshadows": "f_", "knowledge": "k_",
             "volumes": "v"}

WORD_LIMIT = 20
DESC_LIMIT = 100
SUMMARY_LIMIT = 80
HOOK_LIMIT = 30
CONTENT_LIMIT = 50
WORDS_TOLERANCE = 0.05


def check_top(data, report):
    """顶层字段与元信息。"""
    for key in TOP_LEVEL:
        if key not in data:
            report.err("结构", f"缺少顶层字段 {key}")
    for key in TOP_LEVEL:
        if key in data and not isinstance(data[key], (dict, list)):
            report.err("结构", f"{key} 类型错误")

    meta = data.get("meta") or {}
    for key in ("schema_version", "title", "author", "genre", "chars",
                "chapters", "analyzed_at", "model", "coverage"):
        if key not in meta:
            report.err("meta", f"缺少必填字段 meta.{key}")
    if meta.get("schema_version") != "2.0":
        report.err("meta", f"schema_version 应为 2.0，当前 {meta.get('schema_version')}")
    if not num(meta.get("chars")) or meta.get("chars", 0) <= 0:
        report.err("meta", f"chars 应为正数，当前 {meta.get('chars')}")
    if not isinstance(meta.get("chapters"), int) or meta.get("chapters", 0) <= 0:
        report.err("meta", f"chapters 应为正整数，当前 {meta.get('chapters')}")
    coverage = meta.get("coverage")
    if (not isinstance(coverage, dict)
            or "chapters_done" not in coverage
            or "chapters_skipped" not in coverage):
        report.err("规则10", "coverage 必须包含 chapters_done / chapters_skipped")
    elif isinstance(meta.get("chapters"), int):
        if coverage["chapters_done"] + coverage["chapters_skipped"] != meta["chapters"]:
            report.err("规则10",
                       f"coverage 加和 {coverage['chapters_done']}+"
                       f"{coverage['chapters_skipped']} != chapters {meta['chapters']}")


def check_ids(data, report):
    """标识全局唯一；返回「标识 → 所属集合」的表，供引用与空间关系判重。"""
    ids = {}
    for collection, prefix in ID_PREFIX.items():
        for item in data.get(collection) or []:
            identifier = item.get("id")
            if not identifier:
                report.err("规则2", f"{collection} 里有条目缺少 id：{str(item)[:60]}")
                continue
            if identifier in ids:
                report.err("规则2", f"id 重复：{identifier}（{ids[identifier]} 与 {collection}）")
            else:
                ids[identifier] = collection
            if not str(identifier).startswith(prefix):
                report.warn("命名", f"{collection} 的 id {identifier} 未使用 {prefix} 前缀")
    return ids


def check_group_attrs(data, report):
    """阵营字段自洽：``group`` 与属性里的组织归属。

    ``group`` 由合并按后期批次更新，属性是抽取时写的全书视角；两者指向不同组织时
    多半是漏改。只查「当前所属」：「门派 / 宗门」常写师承或旧势力，属于正常历史。
    """
    org_names = {item.get("name") for item in data.get("entities") or []
                 if item.get("type") == "org"}
    for entity in data.get("entities") or []:
        group = (entity.get("group") or "").strip()
        owner = ((entity.get("attrs") or {}).get("所属") or "").strip()
        if (group and owner and owner != group
                and owner in org_names and group not in ("散修", "其他")):
            report.warn("字段", f"实体 {entity.get('id')} 的 group={group} 与 "
                                f"attrs.所属={owner} 不一致，确认阵营字段")


def check_relation_enums(data, report):
    """关系类型枚举。"""
    for relation in data.get("relations") or []:
        if relation.get("type") not in RELATION_TYPES:
            report.err("规则3", f"关系类型越界：{relation.get('type')}"
                                f"（{relation.get('s')}→{relation.get('t')}）")


def check_ranges(data, report):
    """零到一区间：关系权重、章节张力、伏笔重要度。"""
    for relation in data.get("relations") or []:
        if not num(relation.get("weight")) or not 0 <= relation["weight"] <= 1:
            report.err("规则4", f"weight 应在 0-1：{relation.get('weight')}"
                                f"（{relation.get('s')}→{relation.get('t')}）")
    for chapter in data.get("chapters") or []:
        if not num(chapter.get("tension")) or not 0 <= chapter["tension"] <= 1:
            report.err("规则4", f"ch{chapter.get('ch')} tension 应在 0-1："
                                f"{chapter.get('tension')}")
    for item in data.get("foreshadows") or []:
        if not num(item.get("importance")) or not 0 <= item["importance"] <= 1:
            report.err("规则4", f"伏笔 {item.get('id')} importance 应在 0-1："
                                f"{item.get('importance')}")


def check_chapter_coverage(data, report, chunk_meta=None):
    """章节覆盖：重复章号、条数与已分析章数、章号越界、断档、字数偏差。"""
    meta = data.get("meta") or {}
    numbers = [chapter.get("ch") for chapter in data.get("chapters") or []]
    if len(set(numbers)) != len(numbers):
        duplicated = [key for key, count in Counter(numbers).items() if count > 1]
        report.err("规则8", f"章节号重复：{duplicated[:10]}")
    done = (meta.get("coverage") or {}).get("chapters_done")
    if isinstance(done, int) and isinstance(meta.get("chapters"), int):
        if len(numbers) > done:
            report.err("规则8", f"chapters 里有 {len(numbers)} 条，但 chapters_done={done}")
        elif len(numbers) < done:
            # 样例允许「只存关键章」，但节奏指标就不能当全量用。
            report.warn("规则8", f"章节摘要非全量：{len(numbers)}/{done}，"
                                 "节奏指标需标注「不完整」")
        if numbers and max(numbers) > meta["chapters"]:
            report.err("规则8", f"章号 {max(numbers)} 超出总章数 {meta['chapters']}")
        if [number for number in numbers if number < 1]:
            report.err("规则8", "存在小于 1 的章号")
        if len(numbers) == done and numbers:
            gaps = sorted(set(range(1, max(numbers) + 1)) - set(numbers))
            if gaps:
                report.warn("规则8", f"章节序列有 {len(gaps)} 处断档（如 {gaps[:5]}）")
        if chunk_meta:
            reference = {item.get("ch"): item.get("words")
                         for item in (chunk_meta.get("chapters") or [])
                         if isinstance(item.get("ch"), int)
                         and isinstance(item.get("words"), int)}
            for chapter in data.get("chapters") or []:
                want = reference.get(chapter.get("ch"))
                got = chapter.get("words")
                if want and isinstance(got, int) and abs(got - want) / want > WORDS_TOLERANCE:
                    report.warn("规则8", f"ch{chapter['ch']} words={got} 与 "
                                         f"chunk-meta {want} 差异 >5%")


def check_foreshadow_payoff(data, report):
    """伏笔回收章不得早于埋设章。"""
    for item in data.get("foreshadows") or []:
        if item.get("payoff_ch") is not None and item.get("plant_ch") is not None:
            if item["payoff_ch"] < item["plant_ch"]:
                report.err("规则9", f"伏笔 {item.get('id')} 回收章 {item['payoff_ch']} "
                                    f"早于埋设章 {item['plant_ch']}")


def check_foreshadow_status(data, report):
    """状态必须与派生规则一致；存储值不可信。"""
    meta = data.get("meta") or {}
    numbers = [chapter.get("ch") for chapter in data.get("chapters") or []]
    live = max(numbers) if numbers else 0
    total = meta.get("chapters") or live
    limit = threshold(live, total)
    for item in data.get("foreshadows") or []:
        if item.get("status") == "dropped":
            continue
        # 超期看沉默时长（距最后一次提及），没有提及数据时退回埋设章。
        expect = expected_status(item, live, limit)
        if item.get("status") is not None and item.get("status") != expect:
            report.err("status", f"伏笔 {item.get('id')} status={item.get('status')}，"
                                 f"按派生规则应为 {expect}（阈值 {limit} 章）")


def check_enums_and_lengths(data, report):
    """枚举取值、字段形态与文本长度。"""
    for entity in data.get("entities") or []:
        # 投影时为悬空父级补的祖先桩只撑结构，不要求完整字段。
        if entity.get("_structure_only"):
            continue
        if entity.get("type") not in ENTITY_TYPES:
            report.err("枚举", f"实体 {entity.get('id')} type 越界：{entity.get('type')}")
        if not entity.get("group"):
            report.err("字段", f"实体 {entity.get('name')} 缺少 group")
        if "aliases" not in entity:
            report.err("字段", f"实体 {entity.get('name')} 缺少 aliases（可为空数组）")
        if not entity.get("desc"):
            report.err("字段", f"实体 {entity.get('name')} 缺少 desc")
        if len(entity.get("desc") or "") > DESC_LIMIT:
            report.warn("长度", f"实体 {entity.get('name')} 简介超过 {DESC_LIMIT} 字")
    for chapter in data.get("chapters") or []:
        if chapter.get("hook_type") not in (None, "") and chapter.get("hook_type") not in HOOK_TYPES:
            report.err("枚举", f"ch{chapter.get('ch')} hook_type 越界：{chapter.get('hook_type')}")
        if chapter.get("emotion") not in (None, "") and chapter.get("emotion") not in EMOTIONS:
            report.err("枚举", f"ch{chapter.get('ch')} emotion 越界：{chapter.get('emotion')}")
        if len(chapter.get("summary") or "") > SUMMARY_LIMIT:
            report.warn("长度", f"ch{chapter.get('ch')} 摘要超过 {SUMMARY_LIMIT} 字")
        if len(chapter.get("hook") or "") > HOOK_LIMIT:
            report.warn("长度", f"ch{chapter.get('ch')} 章末钩子超过 {HOOK_LIMIT} 字")
    for item in data.get("foreshadows") or []:
        if item.get("status") not in FORESHADOW_STATUS:
            report.err("枚举", f"伏笔 {item.get('id')} status 越界：{item.get('status')}")
        if len(item.get("content") or "") > CONTENT_LIMIT:
            report.warn("长度", f"伏笔 {item.get('id')} content 超过 {CONTENT_LIMIT} 字")
        hit = next((mark for mark in SPOILER_MARKS if mark in (item.get("content") or "")), None)
        if hit:
            report.warn("剧透", f"伏笔 {item.get('id')} content 含「{hit}」，像回收期视角；"
                                f"reader 在 plant_ch 之后原样显示，改成埋设时可见的信息")
    for entity in data.get("entities") or []:
        desc = entity.get("desc") or ""
        hit = next((mark for mark in SPOILER_MARKS if mark in desc), None)
        if hit and not (entity.get("desc_safe") or entity.get("desc_by_ch")):
            report.warn("剧透", f"实体 {entity.get('id')} desc 含「{hit}」，且没有 desc_safe；"
                                f"页面会原样展示全书视角说明")
    for concept in data.get("concepts") or []:
        if concept.get("kind") not in CONCEPT_KINDS:
            report.err("枚举", f"设定 {concept.get('id')} kind 越界：{concept.get('kind')}")


def check_volumes(data, report):
    """卷：起止章号与卷间重叠。"""
    volumes = data.get("volumes") or []
    for volume in volumes:
        start, end = volume.get("ch_start"), volume.get("ch_end")
        if isinstance(start, int) and isinstance(end, int) and end < start:
            report.err("卷", f"卷 {volume.get('id')} 的 ch_end < ch_start")
    for index in range(len(volumes) - 1):
        current, following = volumes[index], volumes[index + 1]
        if (isinstance(current.get("ch_end"), int)
                and isinstance(following.get("ch_start"), int)
                and current["ch_end"] >= following["ch_start"]):
            report.err("卷", f"卷 {current.get('id')} 与下一卷章号重叠")
    for chapter in data.get("chapters") or []:
        if chapter.get("volume") and chapter["volume"] not in {v.get("id") for v in volumes}:
            report.warn("卷", f"ch{chapter.get('ch')} 的 volume {chapter['volume']} 不在 volumes 中")
            break
