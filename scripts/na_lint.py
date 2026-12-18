"""批次校验规则：单批校验与跨批一致性。

规则集中在这一层，入口只负责参数解析、台账与输出；合并前复查直接复用本模块。
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from novel_atlas.core.book import CONFIDENCE_RANK
from novel_atlas.core.diagnostics import LEVEL_ERROR, LEVEL_WARNING, Report
from novel_atlas.core.enums import (
    CONCEPT_KINDS,
    EMOTIONS,
    ENTITY_TYPES,
    GEO_BRANCHES,
    HOOK_TYPES,
    RELATION_TYPES,
)
from novel_atlas.core.evidence import EvidenceChecker
from novel_atlas.core.names import GENERIC_NAME_RE, entity_id, is_generic_alias, norm
from novel_atlas.core.refs import EntityIndex, resolve_value, spec_for
from novel_atlas.places.taxonomy import type_level as place_type_level

CONFIDENCE_LEVELS = set(CONFIDENCE_RANK)
ID_RE = re.compile(r"^[a-z0-9_]+$")
# 占位式标识：多个实体共用同一个，合并阶段无从判断它指谁
PLACEHOLDER_ID_RE = re.compile(r"^e_(?:(?:new|tmp|temp|null|none)_?\d{1,6}|\d{1,4})$")

MAX_DESC_CHARS = 100
MAX_SUMMARY_CHARS = 80
MAX_HOOK_CHARS = 30
MAX_FORESHADOW_CONTENT = 50
WORDS_TOLERANCE = 0.05
MAX_SHOWN = 6
MAX_UNRESOLVED = 8

# 目录索引的旧称呼：设计文档与既有调用方按这个名字用，实现已收敛到引用索引
KnownRefs = EntityIndex


def _entity_parent_msg(name, parent):
    """父级写实体标识的统一文案：单批与跨批共用，全量校验时好去重。"""
    return (f"地点 {name} 的 parent={parent} 是实体 id；parent 只表达地理包含，"
            "必须写地点 id 或地名。势力归属放 attrs.所属势力（势力有驻地地点时挂驻地）")


def check(batch, meta, chapters_dir, records=None, known=None):
    """校验单个批次。返回 ``(错误文案, 警告文案)``。

    ``records`` 给定时顺带收集带错误码的明细。``known`` 是目录里已有的实体索引；
    关系端点允许引用前面批次建立的实体，章节登记仍只认本批。``known=None``
    表示只校验本批。
    """
    has_catalog = known is not None
    report = Report()

    def err(code, message):
        report.err(code, message)

    def warn(code, message):
        report.warn(code, message)

    def result():
        if records is not None:
            records.extend(report.records())
        return report.messages(LEVEL_ERROR), report.messages(LEVEL_WARNING)

    if not isinstance(batch, dict):
        err("batch_not_object", "批次不是 JSON 对象")
        return result()

    ids = set()
    name_index = {}
    for key in ("entities", "foreshadows", "places", "concepts", "volumes"):
        for item in batch.get(key) or []:
            if not isinstance(item, dict):
                err("item_not_object", f"{key} 有非对象条目")
                continue
            ident = item.get("id")
            if not ident:
                # 新实体允许不写标识：合并阶段会按名字加类型派生一个确定性的。
                # 但已有标识必须是合法形态，且不能是占位写法。
                if key != "entities":
                    err("id_missing", f"{key} 的条目必须有 id")
            elif not ID_RE.fullmatch(str(ident)):
                err("id_format", f"{key} 的 id 不符合 ^[a-z0-9_]+$：{ident}")
            elif PLACEHOLDER_ID_RE.match(str(ident)):
                err("id_placeholder",
                    f"{key} 的 id 是占位写法：{ident}；新实体请留空 id 让脚本派生，或用名字拼写")
            elif ident in ids:
                err("id_duplicate", f"id 重复：{ident}")
            else:
                ids.add(ident)
            if key == "entities":
                # 留空标识的实体按合并规则派生；这里只为收集正名与类型
                entity_key = str(ident) if ident else entity_id(item.get("name"), item.get("type"))
                name_key = norm(item.get("name") or "")
                if name_key:
                    name_index.setdefault(name_key, set()).add(entity_key)
                if item.get("type") not in ENTITY_TYPES:
                    err("entity_type_invalid",
                        f"实体 {ident} 的 type 越界：{item.get('type')}")
                if len(item.get("desc") or "") > MAX_DESC_CHARS:
                    warn("entity_desc_too_long", f"实体 {ident} 简介超过 {MAX_DESC_CHARS} 字")
                # 职务与称谓不是这个人的名字：两个不同角色都可能被叫同一个称谓
                for alias in item.get("aliases") or []:
                    if is_generic_alias(alias):
                        warn("entity_alias_generic",
                             f"实体 {ident} 的别名「{alias}」是职务/泛称，不指向具体的人："
                             "merge 不会用它合并，不同角色共用时会被并成一个人。"
                             "只保留原文里的专称")

    # 引用解析的唯一出处：本批索引 + 目录索引（本批优先）
    local = EntityIndex.from_batches([("", batch)])
    index = local.merged(known) if has_catalog else local
    local_names = set(name_index)

    # 同名不同类型才是歧义：引用写正名判断不了指谁
    for name_key, hits in sorted(name_index.items()):
        kinds = {str(local.types.get(hit)) for hit in hits}
        if len(kinds) > 1:
            kinds_text = "、".join(sorted(kinds))
            err("entity_name_ambiguous",
                f"实体正名「{name_key}」在本批对应类型不同的实体（{kinds_text}）："
                "引用写正名指不清，请写成更完整的正名；确属两个实体就按模板手写可区分的 id")

    def ref_ok(path, value):
        """按引用契约判断引用是否可解析。

        范围与允许写法都从契约表里读，规则函数不再各自决定。本批同名多类型
        也算「出现过」：这类输入已由歧义规则单独报错，再补一条只是重复噪音。
        """
        spec = spec_for(path)
        scope = local if spec.scope == "local" else index
        if scope.ref(value, spec.forms) is not None:
            return True
        name_key = norm(str(value))
        return ("name" in spec.forms and name_key in local_names
                and not GENERIC_NAME_RE.match(name_key))

    def _entities():
        # 战力时间线的章号回退与同条重复，合并后才集中爆；批次阶段就报出来。
        # 重复的判法与合并、校验一致：（章号, 境界, 小阶段）。
        # 境界是体系里没有的名字时这里不判对错：批次校验看不到体系文件，
        # 交给合并阶段收进待处理清单。
        for entity in batch.get("entities") or []:
            if not isinstance(entity, dict):
                continue
            previous, keys = None, set()
            for item in entity.get("power_history") or []:
                if not isinstance(item, dict):
                    err("power_history_not_object",
                        f"实体 {entity.get('id')} 的 power_history 含非对象条目")
                    continue
                chapter = item.get("ch")
                if not isinstance(chapter, int) or isinstance(chapter, bool):
                    err("power_history_ch_invalid",
                        f"实体 {entity.get('id')} 的 power_history 章号不是整数：{chapter}")
                    continue
                if not isinstance(item.get("realm"), str) or not item["realm"].strip():
                    err("power_history_realm_missing",
                        f"实体 {entity.get('id')} 的 power_history 缺少境界（ch{chapter}）："
                        "体系里有就写它的 id，没有就写原文里的境界名")
                if previous is not None and chapter < previous:
                    err("power_history_order",
                        f"实体 {entity.get('id')} 的 power_history 章号回退："
                        f"ch{chapter} 出现在 ch{previous} 之后")
                key = (chapter, item.get("realm"), item.get("stage"))
                if key in keys:
                    err("power_history_duplicate",
                        f"实体 {entity.get('id')} 的 power_history 在 ch{chapter} 重复了同一条"
                        f"（{item.get('realm')}·{item.get('stage') or '无小阶段'}）：合并成一条")
                keys.add(key)
                previous = chapter

    def _relations():
        for relation in batch.get("relations") or []:
            for side in ("s", "t"):
                if not relation.get(side):
                    err("relation_endpoint_missing", f"关系缺少 {side}")
                elif not ref_ok(f"relations.{side}", relation[side]):
                    message = (f"关系 {side}={relation[side]} 不在本批实体中"
                               "（端点写实体 id 或正名都可以）")
                    if has_catalog:
                        message += "；目录里也没有这个 id / 正名"
                    err("relation_endpoint_unknown", message + index.hint(relation[side]))
            if relation.get("weight") is not None and not 0 <= relation["weight"] <= 1:
                err("relation_weight_range",
                    f"关系 {relation.get('s')}→{relation.get('t')} 的 weight 越界："
                    f"{relation['weight']}")
            # 置信度只用于分流人工复核，不进任何校验条件；但写错枚举等于没写
            if relation.get("confidence") is not None \
                    and relation["confidence"] not in CONFIDENCE_LEVELS:
                err("relation_confidence_invalid",
                    f"关系 {relation.get('s')}→{relation.get('t')} 的 confidence 越界："
                    f"{relation['confidence']}（只允许 high / medium / low）")
            if relation.get("type") not in RELATION_TYPES:
                err("relation_type_invalid",
                    f"关系 {relation.get('s')}→{relation.get('t')} 的 type 越界："
                    f"{relation.get('type')}")

    def _concepts():
        for concept in batch.get("concepts") or []:
            if isinstance(concept, dict) and concept.get("kind") not in CONCEPT_KINDS:
                err("concept_kind_invalid",
                    f"概念 {concept.get('id') or concept.get('name')} 的 kind 越界："
                    f"{concept.get('kind')}")

    def _chapters():
        expected = {int(item["ch"]): item for item in (meta.get("chapters") or [])
                    if str(item.get("ch", "")).isdigit()}
        for chapter in batch.get("chapters") or []:
            number = chapter.get("ch")
            if not isinstance(number, int):
                err("chapter_ch_not_int", f"chapters[].ch 不是整数：{number}")
                continue
            if expected and number not in expected:
                err("chapter_out_of_meta", f"chapters[].ch={number} 不在 chunk-meta 的章段内")
            if chapters_dir and not (chapters_dir / f"ch-{number:04d}.txt").exists():
                err("chapter_file_missing", f"找不到章节文件 chapters/ch-{number:04d}.txt")
            reference = expected.get(number)
            if reference and isinstance(chapter.get("words"), int):
                want = reference.get("words") or 0
                if want and abs(chapter["words"] - want) / want > WORDS_TOLERANCE:
                    err("chapter_words_mismatch",
                        f"ch{number} words={chapter['words']} 与 chunk-meta {want} 差异 >5%")
            elif not isinstance(chapter.get("words"), int):
                warn("chapter_words_missing", f"ch{number} 缺少 words，无法与 chunk-meta 核对")
            if len(chapter.get("summary") or "") > MAX_SUMMARY_CHARS:
                err("chapter_summary_too_long",
                    f"ch{number} summary 超过 {MAX_SUMMARY_CHARS} 字")
            if len(chapter.get("hook") or "") > MAX_HOOK_CHARS:
                err("chapter_hook_too_long", f"ch{number} hook 超过 {MAX_HOOK_CHARS} 字")
            if chapter.get("tension") is not None and not 0 <= chapter["tension"] <= 1:
                err("chapter_tension_range", f"ch{number} tension 越界：{chapter['tension']}")
            if chapter.get("hook_type") is not None \
                    and chapter["hook_type"] not in HOOK_TYPES:
                err("chapter_hook_type_invalid",
                    f"ch{number} hook_type 越界：{chapter['hook_type']}")
            if chapter.get("emotion") is not None and chapter["emotion"] not in EMOTIONS:
                err("chapter_emotion_invalid", f"ch{number} emotion 越界：{chapter['emotion']}")
            for ref in chapter.get("new_entities") or []:
                if not ref_ok("chapters.new_entities", ref):
                    err("chapter_ref_unknown",
                        f"ch{number} 的 new_entities 引用了本批不存在的实体：{ref}"
                        "（写 id 或正名）")
            for ref in chapter.get("new_foreshadows") or []:
                if not ref_ok("chapters.new_foreshadows", ref):
                    err("chapter_ref_unknown", f"ch{number} 引用了本批不存在的 id：{ref}")
            for battle in chapter.get("battles") or []:
                for side in ("a", "b"):
                    if not battle.get(side):
                        continue
                    if not ref_ok(f"chapters.battles.{side}", battle[side]):
                        err("chapter_battle_unknown",
                            f"ch{number} battles 引用了本批不存在的实体：{battle[side]}"
                            "（写 id 或正名）" + index.hint(battle[side]))
                        continue
                    entity_key = (resolve_value(index, f"chapters.battles.{side}", battle[side])
                                  or str(battle[side]))
                    # 参战双方必须是人物。有全集时连跨批引用一起判
                    entity_type = index.types.get(entity_key)
                    if (entity_type is not None or has_catalog) and entity_type != "character":
                        err("chapter_battle_not_character",
                            f"ch{number} battles 的 {battle[side]} 不是人物"
                            f"（type={entity_type or '非实体'}）")

    def _places():
        # 层级与分支不是剧情，但缺了会让地点志退化成平铺、地图分层掉到骨架
        no_taxonomy = [place for place in batch.get("places") or []
                       if isinstance(place, dict)
                       and (place.get("level") is None or not place.get("branch"))]
        if no_taxonomy:
            names = "、".join(str(place.get("name") or place.get("id") or "?")
                             for place in no_taxonomy[:MAX_SHOWN])
            warn("place_taxonomy_missing",
                 f"{len(no_taxonomy)} 个地点缺 level / branch（{names}"
                 + ("…" if len(no_taxonomy) > MAX_SHOWN else "")
                 + "）：地点志 L1–L4 与地图分层会退化，按地点分类文档补")

        for place in batch.get("places") or []:
            if (isinstance(place, dict) and place.get("branch")
                    and place["branch"] not in GEO_BRANCHES):
                err("place_branch_invalid",
                    f"地点 {place.get('name') or place.get('id')} 的 branch 越界："
                    f"{place['branch']}")
        # 批内父级也在时，顺手判「子分支等于父分支」；父级在别的批次时由跨批校验判
        places = [place for place in batch.get("places") or [] if isinstance(place, dict)]
        by_place_id = {str(place["id"]): place for place in places if place.get("id")}
        by_place_name = {norm(str(place["name"])): place for place in places if place.get("name")}
        for place in places:
            parent = place.get("parent")
            if not place.get("branch") or not isinstance(parent, str) or not parent:
                continue
            parent_place = by_place_id.get(parent) or by_place_name.get(norm(parent))
            parent_branch = parent_place.get("branch") if parent_place else None
            if parent_branch and parent_branch != place["branch"]:
                err("place_branch_parent_mismatch",
                    f"地点 {place.get('name') or place.get('id')} 的 branch={place['branch']} "
                    f"与父级 {parent_place.get('name') or parent} 的 branch={parent_branch} "
                    "不一致")

        # 只查「缺字段」不够：非顶层没有父级是结构错误，合并不会修
        for place in batch.get("places") or []:
            if (isinstance(place, dict) and isinstance(place.get("level"), int)
                    and not isinstance(place.get("level"), bool)
                    and place["level"] > 1 and not place.get("parent")):
                err("place_parent_missing",
                    f"地点 {place.get('name') or place.get('id')} 是 L{place['level']} "
                    "但没有 parent（L1 才能为空），按地点分类文档补")

        # 父级是地理包含，不是势力归属
        for place in batch.get("places") or []:
            if not isinstance(place, dict):
                continue
            parent = place.get("parent")
            if (isinstance(parent, str) and parent
                    and (parent in local.types or parent.startswith("e_"))):
                err("place_parent_entity_id",
                    _entity_parent_msg(place.get("name") or place.get("id"), parent))

        # 名称类型能收窄层级：只查「判高」这一侧，避免把谷中宗门误判
        for place in batch.get("places") or []:
            if not isinstance(place, dict):
                continue
            level, name = place.get("level"), str(place.get("name") or "")
            inferred = place_type_level(name)
            if inferred == 3 and isinstance(level, int) \
                    and not isinstance(level, bool) and level > 3:
                warn("place_level_conflict",
                     f"地点 {name} 判为 L{level}，但名称类型（山/谷/坊市等）按 "
                     "地点分类文档应为 L3；确认后改成 L3 或补原文依据")

    def _foreshadows():
        for foreshadow in batch.get("foreshadows") or []:
            if foreshadow.get("importance") is not None \
                    and not 0 <= foreshadow["importance"] <= 1:
                err("foreshadow_importance_range",
                    f"伏笔 {foreshadow.get('id')} importance 越界：{foreshadow['importance']}")
            if len(foreshadow.get("content") or "") > MAX_FORESHADOW_CONTENT:
                warn("foreshadow_content_too_long",
                     f"伏笔 {foreshadow.get('id')} 的 content 超过 "
                     f"{MAX_FORESHADOW_CONTENT} 字，页面台账会截断")
            if foreshadow.get("confidence") is not None \
                    and foreshadow["confidence"] not in CONFIDENCE_LEVELS:
                err("foreshadow_confidence_invalid",
                    f"伏笔 {foreshadow.get('id')} 的 confidence 越界："
                    f"{foreshadow['confidence']}（只允许 high / medium / low）")

    def _evidence():
        # 证据规则与档案校验共用一份实现
        class _LintReport:
            """把证据校验的「规则, 文案, 码」接到诊断容器上。

            失败台账只认机器码，没给具体码的证据问题统一记 evidence。
            """

            def err(self, _rule, message, code=""):
                err(code or "evidence", message)

            def warn(self, _rule, message, code=""):
                warn(code or "evidence", message)

        chapters_total = meta.get("chapters_found")
        if not isinstance(chapters_total, int):
            chapters_total = len(meta.get("chapters") or []) or None
        EvidenceChecker(_LintReport(), chapters_total=chapters_total,
                        chapters_dir=chapters_dir).check(batch)

    _entities()
    _relations()
    _concepts()
    _chapters()
    _places()
    _foreshadows()
    _evidence()
    return result()


def check_cross_batch(pairs):
    """跨批次一致性：批内各自合法、合起来才暴露的问题。

    单批校验看不见「同一个标识在两批里指向不同地名」——每批都自洽，合并才撞车；
    也看不见「父级写的标识或地名在整本书里都不存在」，合并会把它静默置空。
    这些规则只能看全部批次，所以挂在全量校验上，合并阶段也调这里。

    返回 ``(错误文案, 警告文案)``；跨批问题的机器码统一记 ``cross_batch``。
    """
    report = Report()
    id_collections = {}
    place_names = {}
    name_ids = {}
    entity_ids = set()
    entity_names = {}
    entity_name_ids = {}
    entity_name_display = {}
    place_by_id = {}
    place_name_to_id = {}
    foreshadow_contents = {}

    for file_name, batch in pairs:
        if not isinstance(batch, dict):
            continue
        for key in ("entities", "places", "concepts", "foreshadows", "volumes"):
            for item in batch.get(key) or []:
                if not isinstance(item, dict) or not item.get("id"):
                    continue
                ident = str(item["id"])
                id_collections.setdefault(ident, set()).add(key)
                if key == "entities":
                    entity_ids.add(ident)
                    name = item.get("name")
                    if name:
                        shown = str(name)
                        kind = str(item.get("type") or "")
                        entity_names.setdefault(ident, set()).add(shown)
                        entity_name_ids.setdefault((norm(shown), kind), set()).add(ident)
                        entity_name_display.setdefault((norm(shown), kind), shown)
        for place in batch.get("places") or []:
            if not isinstance(place, dict):
                continue
            place_id, name = place.get("id"), place.get("name")
            if place_id:
                place_by_id[str(place_id)] = place
            if place_id and name:
                place_names.setdefault(str(place_id), set()).add(str(name))
                name_ids.setdefault(norm(str(name)), set()).add(str(place_id))
                place_name_to_id.setdefault(norm(str(name)), []).append(str(place_id))
        for foreshadow in batch.get("foreshadows") or []:
            if not isinstance(foreshadow, dict):
                continue
            ident, content = foreshadow.get("id"), foreshadow.get("content")
            if ident and content:
                foreshadow_contents.setdefault(str(ident), {}).setdefault(
                    str(content), file_name)

    # 1) 一个标识对应多个地名：引用键有歧义，合并会直接拒绝
    for place_id, names in sorted(place_names.items()):
        if len(names) > 1:
            shown = "、".join(sorted(names)[:MAX_SHOWN]) + ("…" if len(names) > MAX_SHOWN else "")
            report.err("cross_batch",
                       f"地点 id 冲突：{place_id} 被 {len(names)} 个地名共用（{shown}）；"
                       "一个 id 只能对应一个地名，改批次里重复的 id 再合并")

    # 1b) 同一个伏笔标识在不同批次指了不同内容
    for ident, contents in sorted(foreshadow_contents.items()):
        if len(contents) < 2:
            continue
        shown = "；".join(
            f"{source}:「{content if len(content) <= 12 else content[:12] + '…'}」"
            for content, source in list(contents.items())[:2])
        report.err("cross_batch",
                   f"伏笔 id 冲突：{ident} 在 {len(contents)} 个批次里指了不同内容"
                   f"（{shown}）；merge 会按内容归并，基 id 归先出现的那条，"
                   "章节引用只会指到它。请给其中一条换一个 id")

    # 2) 跨表重名：标识要跨全部集合唯一
    for ident, collections in sorted(id_collections.items()):
        if len(collections) > 1:
            report.err("cross_batch",
                       f"id 跨表重名：{ident} 同时出现在 {'、'.join(sorted(collections))}；"
                       "id 必须全局唯一")

    # 3) 父级解析不到：合并会静默置空，地点悄悄变成无根
    unresolved, seen = [], set()
    for file_name, batch in pairs:
        for place in batch.get("places") or []:
            parent = place.get("parent")
            if not isinstance(parent, str) or not parent:
                continue
            if parent in entity_ids:
                report.err("cross_batch", _entity_parent_msg(
                    str(place.get("name") or place.get("id")), parent))
                continue
            if parent in place_names or norm(parent) in name_ids:
                continue
            key = (str(place.get("name") or place.get("id")), parent)
            if key in seen:
                continue
            seen.add(key)
            unresolved.append((file_name, key[0], parent))
    for file_name, name, parent in unresolved[:MAX_UNRESOLVED]:
        report.err("cross_batch",
                   f"地点 {name} 的 parent={parent} 在全部批次里找不到（{file_name}）；"
                   "merge 会把它置空，请改成地点 id 或地名")
    if len(unresolved) > MAX_UNRESOLVED:
        report.err("cross_batch",
                   f"另有 {len(unresolved) - MAX_UNRESOLVED} 个地点的 parent 解析不到")

    # 4) 一个地名对应多个标识：合并保留先出现的，换批次顺序就换标识
    for name, id_set in sorted(name_ids.items()):
        if len(id_set) > 1:
            report.warn("cross_batch",
                        f"地名「{name}」在不同批次用了 {len(id_set)} 个 id"
                        f"（{'、'.join(sorted(id_set))}）；合并只保留先出现的那个"
                        "（子地点引用会自动重映射），建议统一成首次的 id")

    # 5) 实体标识与正名要一一对应
    for entity_key, names in sorted(entity_names.items()):
        if len(names) > 1:
            shown = "、".join(sorted(names)[:MAX_SHOWN]) + ("…" if len(names) > MAX_SHOWN else "")
            report.err("cross_batch",
                       f"实体 id 冲突：{entity_key} 被 {len(names)} 个正名共用（{shown}）；"
                       "一个 id 只能对应一个实体，改批次里重复的 id 再合并")
    for key, id_set in sorted(entity_name_ids.items()):
        if len(id_set) > 1:
            shown = entity_name_display.get(key, key[0])
            kind = f"（{key[1]}）" if key[1] else ""
            report.warn("cross_batch",
                        f"实体「{shown}」{kind}在不同批次用了 {len(id_set)} 个 id"
                        f"（{'、'.join(sorted(id_set))}）；merge 会按名称合并，"
                        "建议统一成首次的 id，避免成员随批次顺序漂移")

    # 6) 子地点的分支必须与父级一致
    for place_id, place in sorted(place_by_id.items()):
        branch = place.get("branch")
        parent = place.get("parent")
        if not branch or not isinstance(parent, str) or not parent:
            continue
        parent_place = place_by_id.get(parent)
        if parent_place is None:
            candidates = place_name_to_id.get(norm(parent)) or []
            parent_place = place_by_id.get(candidates[0]) if candidates else None
        parent_branch = parent_place.get("branch") if isinstance(parent_place, dict) else None
        if parent_branch and parent_branch != branch:
            report.err("cross_batch",
                       f"地点 {place.get('name') or place_id} 的 branch={branch} 与父级 "
                       f"{parent_place.get('name') or parent_place.get('id')} 的 "
                       f"branch={parent_branch} 不一致；branch 必须与父级相同，按地点分类文档改")
    return report.messages(LEVEL_ERROR), report.messages(LEVEL_WARNING)


# ---- 入口执行体 ------------------------------------------------------------

FAILURE_LOG = "failures.jsonl"


def _content_sha(path):
    import hashlib
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:8]


def _existing_entries(log_path):
    if not log_path.exists():
        return []
    out = []
    for line in log_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return out


class FailureLog:
    """失败样本台账的追加写入器。

    台账只在一次运行开始时读一次，之后在内存里累加——全量校验时几十个批次都失败，
    逐条重读整个文件会变成平方级开销。

    这份台账不是日志，是**样本**：错误分布决定下一步该加哪条规则。
    """

    def __init__(self, book, enabled: bool = True):
        self.enabled = enabled
        self.path = Path(book) / "out" / FAILURE_LOG
        self.entries = _existing_entries(self.path) if enabled else []

    def append(self, name, path, records):
        """记一次失败；返回写入的记录，未启用时返回 ``None``。"""
        if not self.enabled:
            return None
        from datetime import datetime
        self.path.parent.mkdir(parents=True, exist_ok=True)
        sha = _content_sha(path) if path and Path(path).exists() else ""
        runs = sum(1 for entry in self.entries if entry.get("batch") == name) + 1
        # 同一份内容被拒了几次：内容一改摘要就变，次数归 1。
        # 这个数比运行次数有用——它区分「改了还没修对」和「没改就重跑」。
        attempt = sum(1 for entry in self.entries
                      if entry.get("batch") == name and entry.get("sha") == sha) + 1
        entry = {
            "schema": 1,
            "ts": datetime.now().astimezone().isoformat(timespec="seconds"),
            "batch": name,
            "sha": sha,
            "runs": runs,
            "attempt": attempt,
            "errors": [item for item in records if item["level"] == "error"],
            "warnings": [item for item in records if item["level"] == "warning"],
        }
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
        self.entries.append(entry)
        return entry


def run_lint_batch(args, script: str) -> int:
    """批次校验入口的执行体。"""
    from novel_atlas.core.batches import load_batches
    from novel_atlas.core.book import batch_file, book_of, chunk_meta, emit_json, read_json

    book = book_of(args.book)
    meta_path = chunk_meta(book)
    meta = read_json(meta_path) if meta_path else {}
    chapters_dir = book / "chapters" if (book / "chapters").is_dir() else None

    if args.all:
        pairs = load_batches(book / "out")
        # 关系端点可以引用前面批次建立的实体：先汇总全部可引用标识与正名，再逐批校验
        known = EntityIndex.from_batches(pairs)
        log = FailureLog(book, enabled=not args.no_log)
        all_errors, all_warnings, rows = [], [], []
        for name, batch in pairs:
            records = []
            errors, warnings = check(batch, meta, chapters_dir, records, known=known)
            if errors:
                # 台账里用不带扩展名的批次名，与单批口径一致
                batch_id = name[:-5] if name.endswith(".json") else name
                log.append(batch_id, book / "out" / name, records)
            all_errors.extend(f"{name}: {message}" for message in errors)
            all_warnings.extend(f"{name}: {message}" for message in warnings)
            rows.append({"batch": name, "errors": len(errors), "warnings": len(warnings)})

        # 跨批一致性：单批都合法、合起来才暴露的问题
        cross_errors, cross_warnings = check_cross_batch(pairs)
        # 父级写实体标识单批已报过同一条文案，总表里不再重复
        cross_errors = [message for message in cross_errors
                        if not any(item.endswith(message) for item in all_errors)]
        all_errors.extend(cross_errors)
        all_warnings.extend(cross_warnings)
        code = 1 if all_errors else 0

        if args.json:
            emit_json("lint_batch", book, code, mode="all", batches=rows,
                      summary={"batches": len(rows), "errors": len(all_errors),
                               "warnings": len(all_warnings),
                               "cross_errors": len(cross_errors),
                               "cross_warnings": len(cross_warnings)},
                      cross={"errors": cross_errors, "warnings": cross_warnings},
                      errors=all_errors, warnings=all_warnings)
            return code

        for row in rows:
            print(f"  {row['batch']}: 错误 {row['errors']} · 警告 {row['warnings']}")
        print(f"跨批检查：错误 {len(cross_errors)} · 警告 {len(cross_warnings)}")
        for message in all_warnings:
            print(f"  ! [warning] {message}")
        for message in all_errors:
            print(f"  ✗ [error] {message}")
        print(f"全部批次 {len(rows)}：错误 {len(all_errors)} · 警告 {len(all_warnings)}")
        return code

    path = batch_file(book, args.batch)
    batch = read_json(path)
    # 单批也要认目录里的实体：关系端点允许引用前面批次的标识或正名
    known = EntityIndex.from_batches(load_batches(book / "out", allow_empty=True))
    records = []
    errors, warnings = check(batch, meta, chapters_dir, records, known=known)
    code = 1 if errors else 0

    if args.json:
        emit_json("lint_batch", book, code, mode="batch", batch=path.name,
                  summary={"errors": len(errors), "warnings": len(warnings)},
                  errors=list(errors), warnings=list(warnings))
    else:
        for message in warnings:
            print(f"  ! [warning] {message}")
        for message in errors:
            print(f"  ✗ [error] {message}")
        print(f"批次 {path.name}：错误 {len(errors)} · 警告 {len(warnings)}")

    if errors:
        entry = FailureLog(book, enabled=not args.no_log).append(path.stem, path, records)
        if entry and not args.json:
            print(f"  已记入 out/{FAILURE_LOG}"
                  f"（第 {entry['attempt']} 次拒绝同一份内容）")
    return code
