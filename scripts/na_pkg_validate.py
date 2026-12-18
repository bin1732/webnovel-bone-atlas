"""档案校验：按契约逐域检查，并提供校验入口的执行体。

校验规则按域拆开，这里只保留编排——建索引，按原顺序逐段调用，诊断都追加进同一个
报告容器。调用顺序就是输出顺序：报告按追加顺序渲染，结构化输出里按规则分组的
键序取决于规则首次出现的顺序，所以顺序不能随意调整。
"""

from __future__ import annotations

import sys
from collections import Counter

from novel_atlas.core.book import book_of, emit_json, read_json
from novel_atlas.core.diagnostics import Report
from novel_atlas.core.store import ALL_DOMAINS, AtlasStore, check_atlas, manifest_path
from novel_atlas.validate import evidence, places, realms, refs, schema
from novel_atlas.validate.common import AtlasIndex, build_index, num  # noqa: F401

__all__ = ["AtlasIndex", "build_index", "num", "Report", "validate", "run_validate"]

WARNING_PREVIEW = 20


def validate(data, report, chunk_meta=None, book=None):
    """按契约校验整份档案，诊断追加进 ``report``。"""
    meta = data.get("meta") or {}

    schema.check_top(data, report)
    ids = schema.check_ids(data, report)
    index = build_index(data, ids)

    # 引用
    refs.check_relation_refs(data, report, index)
    refs.check_place_refs(data, report, index)
    # 地理层级与地点首现章
    places.check_levels(data, report, index)
    places.check_first_ch(data, report, index)
    realms.check_first_ch_groups(data, report)
    refs.check_entity_parents(data, report, index)
    # 境界轨迹与阵营字段自洽
    realms.check_attrs_realm(data, report)
    schema.check_group_attrs(data, report)
    # 枚举与区间
    schema.check_relation_enums(data, report)
    schema.check_ranges(data, report)
    # 境界结构、战力时间线、父级成环
    realms.check_families(data, report)
    realms.check_power_timeline(data, report, index)
    refs.check_cycles(data, report, index)
    # 章节覆盖、伏笔回收与状态
    schema.check_chapter_coverage(data, report, chunk_meta)
    schema.check_foreshadow_payoff(data, report)
    schema.check_foreshadow_status(data, report)
    # 枚举、长度与字段形态
    schema.check_enums_and_lengths(data, report)

    # 证据坐标与原文片段；空间关系复用同一份章文本
    checker = evidence.check(data, report, meta, book)
    places.check_spatial(data, report, index, checker.chapter_text)
    places.check_map_layout(data, report, index)
    schema.check_volumes(data, report)


def _require_atlas(book) -> None:
    """档案目录是唯一数据目录：旧书先迁移。"""
    if manifest_path(book).is_file():
        return
    if (book / "data.json").is_file():
        raise SystemExit(
            f"这本书只有 data.json，还没有 atlas/\n"
            f"  先运行：python \"<SKILL_DIR>/scripts/slices.py\" --book \"{book}\" migrate\n"
            "  迁移会生成 atlas/ 并删除旧 data.json；之后所有命令只认 atlas。")
    raise SystemExit(f"缺少 {manifest_path(book)}\n"
                     f"  先跑 python \"<SKILL_DIR>/scripts/merge.py\" --book \"{book}\" "
                     "生成 atlas 目录")


def run_validate(args, script: str) -> int:
    """校验入口的执行体。"""
    book = book_of(args.book)
    _require_atlas(book)
    data = AtlasStore(book, needs=ALL_DOMAINS).data
    if (book / "data.json").is_file():
        # 迁移时保留的旧文件可能已经过时，只提示不读。
        print(f"注意      {book / 'data.json'} 未参与校验（atlas/ 是唯一数据目录）",
              file=sys.stderr)

    report = Report()
    for message in check_atlas(book):
        report.err("atlas", message)
    chunk_meta = read_json(book / "chunk-meta.json", None)
    validate(data, report, chunk_meta=chunk_meta, book=book)

    if args.first_ch:
        chapters_dir = book / "chapters"
        if not chapters_dir.is_dir():
            raise SystemExit(f"{chapters_dir} 不存在：--first-ch 需要分章原文")
        from novel_atlas.mentions import build_corpus, place_first_mismatch
        corpus, spans = build_corpus(chapters_dir)
        for row in place_first_mismatch(data, corpus, spans):
            report.warn("首现", f"地点 {row['name']}（{row['id']}）first_ch={row['first_ch']}，"
                                f"原文首现在 ch{row['text_first_ch']}，确认后回写")

    error_counts = Counter(rule for rule, _ in report.errors)
    warning_counts = Counter(rule for rule, _ in report.warnings)
    code = 1 if report.errors or (args.strict and report.warnings) else 0

    if args.json:
        emit_json(
            "validate", book, code,
            counts={"entities": len(data.get("entities") or []),
                    "relations": len(data.get("relations") or []),
                    "chapters": len(data.get("chapters") or []),
                    "foreshadows": len(data.get("foreshadows") or []),
                    "realms": len(data.get("realms") or []),
                    "places": len(data.get("places") or [])},
            summary={"errors": len(report.errors), "warnings": len(report.warnings),
                     "errors_by_rule": dict(error_counts),
                     "warnings_by_rule": dict(warning_counts),
                     "strict": bool(args.strict)},
            errors=[{"rule": rule, "message": message} for rule, message in report.errors],
            warnings=[{"rule": rule, "message": message} for rule, message in report.warnings],
        )
        return code

    print(f"校验 {manifest_path(book).parent}")
    print(f"  实体 {len(data.get('entities') or [])} · 关系 {len(data.get('relations') or [])}"
          f" · 章节 {len(data.get('chapters') or [])} · 伏笔 {len(data.get('foreshadows') or [])}"
          f" · 境界 {len(data.get('realms') or [])}")

    for rule, message in report.errors:
        print(f"  ✗ [{rule}] {message}")
    if report.warnings:
        shown = report.warnings[:WARNING_PREVIEW]
        for rule, message in shown:
            print(f"  ! [{rule}] {message}")
        if len(report.warnings) > len(shown):
            print(f"  ! …另有 {len(report.warnings) - len(shown)} 条警告")

    print()
    if report.errors:
        print(f"结果：不通过 · 错误 {len(report.errors)}（{dict(error_counts)}）"
              f" · 警告 {len(report.warnings)}（{dict(warning_counts)}）")
        return code
    if args.strict and report.warnings:
        print(f"结果：严格模式不通过 · 警告 {len(report.warnings)}（{dict(warning_counts)}）")
        return code
    print(f"结果：通过 · 警告 {len(report.warnings)}（{dict(warning_counts)}）"
          if report.warnings else "结果：通过")
    return code
