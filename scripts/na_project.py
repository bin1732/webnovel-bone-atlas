"""投影入口的执行体：把全书档案投影成「只看前 N 章」的独立副本。

产物是档案形态的书目录，可直接交给构建、校验与导出（它们只认档案目录）。
投影后自动校验，校验不过默认不写产物。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from novel_atlas.core.book import book_of
from novel_atlas.core.diagnostics import Report
from novel_atlas.core.store import ALL_DOMAINS, AtlasStore, write_atlas
from novel_atlas.cutoff import filter_data
from novel_atlas.validate import validate

DEFAULT_TEXT_MODE = "safe"
TEXT_POLICY = {"safe": True, "strict": "strict", "raw": False}
PREVIEW = 20


def run_project(args, script: str) -> int:
    """投影入口的执行体。"""
    if args.cutoff < 1:
        raise SystemExit("--cutoff 必须是正整数")

    book = book_of(args.book)
    out_dir = Path(args.out).expanduser() if args.out else book / f"project-{args.cutoff}"
    # 副本是整个档案目录：输出目录若就是书目录本身，整本档案会被前 N 章的投影盖掉。
    if out_dir.resolve() == book:
        raise SystemExit(
            f"--out 不能是书目录本身（{book}）：投影会覆盖整本档案。\n"
            f"  不传 --out 就写在 {book / f'project-{args.cutoff}'}；要另放请给别的目录")

    data = AtlasStore(book, needs=ALL_DOMAINS).data
    mode = args.text or DEFAULT_TEXT_MODE
    projected = filter_data(data, args.cutoff, redact_text=TEXT_POLICY[mode])

    report = Report()
    validate(projected, report)
    for rule, message in report.warnings[:PREVIEW]:
        print(f"  ! [{rule}] {message}")
    if report.errors:
        for rule, message in report.errors[:PREVIEW]:
            print(f"  ✗ [{rule}] {message}", file=sys.stderr)
        print(f"投影校验失败：{len(report.errors)} 个错误", file=sys.stderr)
        if not args.skip_validate:
            return 1

    out_dir.mkdir(parents=True, exist_ok=True)
    target = write_atlas(out_dir, projected)
    if args.name:
        with open(out_dir / args.name, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(projected, ensure_ascii=False, indent=2))
    if (out_dir / "data.json").is_file() and args.name != "data.json":
        # 旧版本的产物是单文件快照；它不参与任何校验或构建，留着只会让人分不清哪份最新。
        print(f"提示    {out_dir / 'data.json'} 是旧版产物，已不参与校验与构建，可自行删除")

    reader = projected.get("_reader") or {}
    print(f"投影  第 {reader.get('cutoff_ch')} / {reader.get('chapter_max')} 章 → {target}")
    print(f"校验  错误 {len(report.errors)} · 警告 {len(report.warnings)}")
    print(f"文本  {mode}（未标安全的简介由页面提示「简介含全书信息」）")
    print(f"下一步  python \"<SKILL_DIR>/scripts/build.py\" --book \"{out_dir}\"")
    return 0
