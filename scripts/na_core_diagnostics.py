"""诊断条目与报告的唯一定义。

校验器各自曾存一套错误与警告的形状：有的按「规则 + 文案」元组，有的按纯文案，
有的带附加字段。这里只保留一个条目模型与一个容器：校验器只负责追加，
既有的输出形状由容器的各个渲染方法还原，文案与退出码不变。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

LEVEL_ERROR = "error"
LEVEL_WARNING = "warning"
# 既不是错也不是建议的提示
LEVEL_INFO = "info"

_CHAPTER_IN_TEXT = re.compile(r"ch(\d+)")

# 这几个码的文案里的 chN 是声称的章号而不是定位，不能记成章号
NO_CHAPTER_CODES = frozenset({"evidence_coord_format"})

# 失败样本台账的稳定机器码 → (等级, 一句说明)。
# 台账与聚合按码归类，改文案不影响下游，改码才会。
CODES = {
    "batch_not_object": (LEVEL_ERROR, "批次文件不是 JSON 对象"),
    "cross_batch": (LEVEL_ERROR, "跨批次一致性问题（id 冲突、parent 悬空、branch 不一致等）"),
    "item_not_object": (LEVEL_ERROR, "集合里有非对象条目"),
    "id_missing": (LEVEL_ERROR, "非实体条目缺少 id"),
    "id_format": (LEVEL_ERROR, "id 不符合 ^[a-z0-9_]+$"),
    "id_placeholder": (LEVEL_ERROR, "id 是 e_new_001 / e_1 这类占位写法"),
    "id_duplicate": (LEVEL_ERROR, "同一批次里 id 重复"),
    "entity_type_invalid": (LEVEL_ERROR, "实体 type 越界"),
    "entity_name_ambiguous": (LEVEL_ERROR, "同名不同类型，引用写正名指不清"),
    "entity_desc_too_long": (LEVEL_WARNING, "实体简介超过 100 字"),
    "entity_alias_generic": (LEVEL_WARNING, "别名是职务/泛称，merge 不会用它合并"),
    "power_history_not_object": (LEVEL_ERROR, "power_history 含非对象条目"),
    "power_history_ch_invalid": (LEVEL_ERROR, "power_history 章号不是整数"),
    "power_history_realm_missing": (LEVEL_ERROR, "power_history 缺少境界"),
    "power_history_order": (LEVEL_ERROR, "power_history 章号回退"),
    "power_history_duplicate": (LEVEL_ERROR, "power_history 同章重复同一条"),
    "relation_endpoint_missing": (LEVEL_ERROR, "关系缺少 s 或 t"),
    "relation_endpoint_unknown": (LEVEL_ERROR, "关系端点不在本批/目录里"),
    "relation_weight_range": (LEVEL_ERROR, "关系 weight 越界"),
    "relation_confidence_invalid": (LEVEL_ERROR, "关系 confidence 越界"),
    "relation_type_invalid": (LEVEL_ERROR, "关系 type 越界"),
    "concept_kind_invalid": (LEVEL_ERROR, "概念 kind 越界"),
    "chapter_ch_not_int": (LEVEL_ERROR, "chapters[].ch 不是整数"),
    "chapter_out_of_meta": (LEVEL_ERROR, "章节号不在 chunk-meta 的章段内"),
    "chapter_file_missing": (LEVEL_ERROR, "找不到章节文件"),
    "chapter_words_mismatch": (LEVEL_ERROR, "章字数与 chunk-meta 差异 >5%"),
    "chapter_words_missing": (LEVEL_WARNING, "章节缺 words，无法与 chunk-meta 核对"),
    "chapter_summary_too_long": (LEVEL_ERROR, "章摘要超过 80 字"),
    "chapter_hook_too_long": (LEVEL_ERROR, "章末钩子超过 30 字"),
    "chapter_tension_range": (LEVEL_ERROR, "章 tension 越界"),
    "chapter_hook_type_invalid": (LEVEL_ERROR, "章 hook_type 越界"),
    "chapter_emotion_invalid": (LEVEL_ERROR, "章 emotion 越界"),
    "chapter_ref_unknown": (LEVEL_ERROR, "章节 new_entities / new_foreshadows 引用不存在"),
    "chapter_battle_unknown": (LEVEL_ERROR, "章节 battles 引用不存在"),
    "chapter_battle_not_character": (LEVEL_ERROR, "章节 battles 的一方不是人物"),
    "place_taxonomy_missing": (LEVEL_WARNING, "地点缺 level / branch"),
    "place_branch_invalid": (LEVEL_ERROR, "地点 branch 越界"),
    "place_branch_parent_mismatch": (LEVEL_ERROR, "子地点 branch 与父级不一致"),
    "place_parent_missing": (LEVEL_ERROR, "L2+ 地点没有 parent"),
    "place_parent_entity_id": (LEVEL_ERROR, "地点 parent 写成了实体 id"),
    "place_level_conflict": (LEVEL_WARNING, "地点层级与名称类型冲突"),
    "foreshadow_importance_range": (LEVEL_ERROR, "伏笔 importance 越界"),
    "foreshadow_content_too_long": (LEVEL_WARNING, "伏笔 content 超过 50 字"),
    "foreshadow_confidence_invalid": (LEVEL_ERROR, "伏笔 confidence 越界"),
    "evidence_not_object": (LEVEL_ERROR, "evidence 不是 {coordinate, quote} 对象"),
    "evidence_extra_keys": (LEVEL_ERROR, "evidence 含多余字段"),
    "evidence_coord_format": (LEVEL_ERROR, "坐标不是 chN / chN:pM"),
    "evidence_ch_out_of_range": (LEVEL_ERROR, "坐标章号超出总章数"),
    "evidence_para_out_of_range": (LEVEL_ERROR, "坐标段号超出该章段数"),
    "evidence_para_mismatch": (LEVEL_ERROR, "quote 不在坐标指向的段落"),
    "evidence_quote_empty": (LEVEL_ERROR, "quote 为空"),
    "evidence_quote_too_long": (LEVEL_ERROR, "quote 超过 120 字"),
    "evidence_quote_newline": (LEVEL_ERROR, "quote 含换行"),
    "evidence_quote_not_found": (LEVEL_WARNING, "quote 在原文里找不到"),
    "evidence_quote_spans_para": (LEVEL_WARNING, "quote 跨了多个段落"),
    "evidence_not_array": (LEVEL_ERROR, "evidence 不是数组"),
    "evidence_empty": (LEVEL_ERROR, "evidence 为空"),
    "evidence_ch_mismatch": (LEVEL_WARNING, "证据章与 first_ch 不一致"),
}


def chapter_of(message):
    """从文案里取第一个 ``chN`` 当章号，取不到返回 ``None``。

    只用于台账归类与汇总，不参与任何判定：文案里没有章号不算错。
    """
    match = _CHAPTER_IN_TEXT.search(str(message))
    return int(match.group(1)) if match else None


@dataclass(frozen=True)
class Diagnostic:
    """一条诊断。

    ``code`` 是输出里的规则名或机器码；``detail_code`` 是可选的更细机器码，
    只有失败样本台账认它；``data`` 是带附加字段的那类输出。
    """

    level: str
    message: str
    code: str = ""
    detail_code: str = ""
    chapter: int | None = None
    data: dict = field(default_factory=dict)


class Report:
    """诊断容器：校验器只负责追加，输出形状由渲染方法还原。"""

    def __init__(self, items=None):
        self.items: list[Diagnostic] = list(items or [])

    def add(self, level, code, message, detail_code="", data=None):
        if NO_CHAPTER_CODES & {code, detail_code}:
            chapter = None
        else:
            chapter = chapter_of(message)
        self.items.append(Diagnostic(level=level, message=message, code=code,
                                     detail_code=detail_code, chapter=chapter,
                                     data=dict(data or {})))

    def err(self, code, message="", detail_code="", data=None):
        self.add(LEVEL_ERROR, code, message, detail_code, data)

    def warn(self, code, message="", detail_code="", data=None):
        self.add(LEVEL_WARNING, code, message, detail_code, data)

    def info(self, code, message="", detail_code="", data=None):
        self.add(LEVEL_INFO, code, message, detail_code, data)

    def extend(self, other):
        self.items.extend(other.items)

    def of(self, level):
        return [item for item in self.items if item.level == level]

    # ---- 渲染：每种形状对应一个既有输出契约 ----

    def pairs(self, level):
        """「规则, 文案」元组列表。"""
        return [(item.code, item.message) for item in self.of(level)]

    def messages(self, level):
        """纯文案列表。"""
        return [item.message for item in self.of(level)]

    def records(self):
        """失败样本台账条目：``{code, level, message, chapter}``，可跨等级混排。"""
        return [{"code": item.detail_code or item.code, "level": item.level,
                 "message": item.message, "chapter": item.chapter} for item in self.items]

    def dicts(self, level):
        """带附加字段的结构化输出：``{rule, ...附加字段, msg}``，文案为空时不带 msg。"""
        out = []
        for item in self.of(level):
            row = {"rule": item.code}
            row.update(item.data)
            if item.message:
                row["msg"] = item.message
            out.append(row)
        return out

    def audit_rows(self, level):
        """审计行：``{code, place, detail}``。"""
        return [{"code": item.code, "place": item.data.get("place"), "detail": item.message}
                for item in self.of(level)]

    def as_result(self, **extra):
        """错误与警告文案集合：``{errors, warnings, ...extra}``。"""
        return {"errors": self.messages(LEVEL_ERROR),
                "warnings": self.messages(LEVEL_WARNING), **extra}

    # ---- 便利属性：按元组解包的调用方 ----

    @property
    def errors(self):
        return self.pairs(LEVEL_ERROR)

    @property
    def warnings(self):
        return self.pairs(LEVEL_WARNING)
