"""页面构建的执行体：把档案注入视图骨架，产出可直接双击打开的页面。

交付形态由一个开关决定，内部拆成两个维度——**数据是否外链**、**素材是否内联**：

- ``single``  数据内嵌 + 素材 base64 内联（默认，发给别人只传一个文件）
- ``assets``  数据内嵌 + 素材拷到 ``<out>/assets/``
- ``link``    数据按域切成 ``atlas-web/*.js`` 外链 + 素材外链

构建前默认先过一遍档案契约校验：把引用错误的数据直接发给读者比不出页面更糟。
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from novel_atlas.core.runtime import book_lock
from novel_atlas.core.book import anomalies_file, book_of, emit_json, read_json
from novel_atlas.core.diagnostics import Report
from novel_atlas.core.store import ALL_DOMAINS, SLICES, AtlasStore, atlas_stale_reason
from novel_atlas.export.assets import (ASSET_RE, DATA_TAG,
                                       _inline_stats, asset_source, inline_assets,
                                       load_asset_manifest, load_viewer_source,
                                       resolve_asset_manifest, template_path)
from novel_atlas.map_levels import compute_map_levels
from novel_atlas.validate import validate as validate_data

DEFAULT_PAGE_NAME = "index.html"
LEGACY_PAGE_NAME = "atlas.html"

DELIVERY_LABELS = {
    "single": "单文件内嵌（数据 + 素材）",
    "assets": "数据内嵌 + 素材外链 assets/",
    "link": "atlas-web 按域加载 + 素材 assets/",
}

# 构建前校验失败时最多逐条列出多少条错误 / 警告。
ERROR_PREVIEW = 12
WARNING_PREVIEW = 8

_COORD_RE = re.compile(r"^ch\d+")
_PARA_RE = re.compile(r"^ch\d+:p\d+$")


def _coord_of(evidence) -> str:
    """证据项可能是字典也可能是裸字符串，统一取出坐标文本。"""
    if isinstance(evidence, dict):
        return evidence.get("coordinate", "") or ""
    return evidence or ""


def _has_chapter(value) -> bool:
    """是否为正整数章号。"""
    return isinstance(value, int) and value > 0


def _lazy_stats(data) -> dict:
    """首屏用：只给计数与证据覆盖率，不加载整份档案。"""
    entities = data.get("entities") or []
    foreshadows = data.get("foreshadows") or []
    places = data.get("places") or []
    relations = data.get("relations") or []

    rows = [
        {"key": "实体", "total": len(entities),
         "coord": sum(1 for e in entities if _has_chapter(e.get("first_ch"))),
         "para": None},
        {"key": "关系", "total": len(relations),
         "coord": sum(1 for r in relations
                      if _has_chapter(r.get("first_ch"))
                      or any(_COORD_RE.match(_coord_of(x)) for x in (r.get("evidence") or []))),
         "para": sum(1 for r in relations
                     if any(_PARA_RE.match(_coord_of(x)) for x in (r.get("evidence") or [])))},
        {"key": "地点", "total": len(places),
         "coord": sum(1 for p in places if _has_chapter(p.get("first_ch"))),
         "para": None},
        {"key": "伏笔", "total": len(foreshadows),
         "coord": sum(1 for f in foreshadows
                      if _has_chapter(f.get("plant_ch"))
                      or _COORD_RE.match(_coord_of(f.get("plant_evidence")))),
         "para": sum(1 for f in foreshadows
                     if _PARA_RE.match(_coord_of(f.get("plant_evidence"))))},
    ]
    total = sum(row["total"] for row in rows)
    covered = sum(row["coord"] for row in rows)
    para_total = sum(row["total"] for row in rows if row["para"] is not None)
    para = sum(row["para"] or 0 for row in rows)

    return {
        "characters": sum(1 for e in entities if e.get("type") == "character"),
        "entities": len(entities),
        "organizations": sum(1 for e in entities if e.get("type") == "org"),
        "concepts": len(data.get("concepts") or []),
        "places": sum(1 for p in places
                      if not p.get("virtual") and not p.get("_structure_only")),
        "chapters": len(data.get("chapters") or []),
        "realms": len(data.get("realms") or []),
        "families": len(data.get("families") or []),
        "pending_realms": sum(1 for r in data.get("realms") or [] if not r.get("verified")),
        "foreshadows": len(foreshadows),
        "paid": sum(1 for f in foreshadows if f.get("payoff_ch")),
        "open": sum(1 for f in foreshadows if not f.get("payoff_ch")),
        "evidence": {"rows": rows, "total": total, "coord": covered, "para": para,
                     "paraTotal": para_total,
                     "pct": round(covered / total * 100) if total else 0},
    }


def _write_lazy_web(out_dir: Path, data, payload_data) -> dict:
    """外链形态：从同一份数据生成按域包装，首屏只留核心字段。"""
    web = out_dir / "atlas-web"
    web.mkdir(parents=True, exist_ok=True)

    counts = {}
    for name, keys in SLICES.items():
        if name == "spatial":
            value = {key: data.get(key) for key in keys}
        else:
            value = data.get(keys[0])
        counts[name] = len(value) if isinstance(value, (list, dict)) else 0
        (web / f"{name}.js").write_text(
            "/* 由 scripts/build.py 生成，勿手改 */\n"
            "window.ATLAS_SLICES = window.ATLAS_SLICES || {};\n"
            f"window.ATLAS_SLICES.{name} = "
            f"{json.dumps(value, ensure_ascii=False, separators=(',', ':'))};\n",
            encoding="utf-8", newline="\n")
    (web / "manifest.js").write_text(
        "/* 由 scripts/build.py 生成，勿手改 */\n"
        f"window.ATLAS_MANIFEST = {json.dumps({'slices': counts}, ensure_ascii=False)};\n",
        encoding="utf-8", newline="\n")

    core = {}
    for key in ("meta", "volumes", "realms", "families", "excluded",
                "view_index", "knowledge"):
        value = data.get(key)
        core[key] = dict(value) if isinstance(value, dict) else value
    core["meta"]["stats"] = _lazy_stats(data)
    for key in ("entities", "relations", "places", "concepts", "foreshadows"):
        core[key] = []
    core["spatial_relations"] = []
    core["map_layout"] = None
    if payload_data.get("_assets"):
        core["_assets"] = payload_data["_assets"]
    for extra in ("anomalies", "_anomalyMeta", "_mapLevels"):
        if extra in payload_data:
            core[extra] = payload_data[extra]
    return core


def _guard_data(data, strict: bool) -> None:
    """构建前的契约校验：有问题就不出页面。"""
    report = Report()
    validate_data(data, report)
    if report.errors:
        for rule, message in report.errors[:ERROR_PREVIEW]:
            print(f"  ✗ [{rule}] {message}", file=sys.stderr)
        if len(report.errors) > ERROR_PREVIEW:
            print(f"  ✗ …另有 {len(report.errors) - ERROR_PREVIEW} 条错误", file=sys.stderr)
        raise SystemExit(f"atlas 校验失败（{len(report.errors)} 个错误），"
                         "修好数据或加 --skip-validate 后再构建")
    if strict and report.warnings:
        for rule, message in report.warnings[:WARNING_PREVIEW]:
            print(f"  ! [{rule}] {message}", file=sys.stderr)
        raise SystemExit(f"严格模式：atlas 有 {len(report.warnings)} 条警告")


def _collect_used_assets(tpl_path: Path, skeleton: str) -> list[str]:
    """骨架、样式、脚本里一共引用了哪些图片占位。"""
    sources = [skeleton]
    css_path = tpl_path.parent / "viewer.css"
    if css_path.exists():
        sources.append(css_path.read_text(encoding="utf-8"))
    if (tpl_path.parent / "viewer.js").exists():
        try:
            sources.append(load_viewer_source(tpl_path))
        except SystemExit:
            pass
    return sorted(set(ASSET_RE.findall("\n".join(sources))))


def run_build(args, script: str) -> int:
    """构建入口的执行体。"""
    book = book_of(args.book)
    data = AtlasStore(book, needs=ALL_DOMAINS).data

    # 流程要走完才出页面：补了批次却没重跑合并，页面就是半成品。
    if not args.allow_stale:
        stale = atlas_stale_reason(book)
        if stale:
            raise SystemExit(f"{stale}\n  （确实要预览半成品加 --allow-stale）")

    asset_mode = "inline" if args.delivery == "single" else "link"
    external = args.delivery == "link"

    if not args.skip_validate:
        _guard_data(data, args.strict)

    # 可选注入疑点索引，让页面与疑点视图同源；不开则首页疑点卡片为空。
    if args.with_anomalies:
        report = read_json(anomalies_file(book, must=True))
        data["anomalies"] = report.get("anomalies") or []
        data["_anomalyMeta"] = {k: v for k, v in report.items() if k != "anomalies"}
    # 地图等级与疑点无关：始终按当前数据算，层筛选才能显示正确的级别。
    data["_mapLevels"] = compute_map_levels(data)

    tpl_path = template_path(args.template)
    if not tpl_path.exists():
        raise SystemExit(f"找不到模板 {tpl_path}")

    out_dir = Path(args.out) if args.out else book
    out_name = args.name or DEFAULT_PAGE_NAME
    out_dir.mkdir(parents=True, exist_ok=True)

    tpl = tpl_path.read_text(encoding="utf-8")
    used_assets = _collect_used_assets(tpl_path, tpl)

    saved_stdout = sys.stdout
    if args.json:
        sys.stdout = sys.stderr
    if asset_mode == "link" and used_assets:
        size = sum((asset_source(tpl_path, rel).stat().st_size
                    for rel in used_assets if asset_source(tpl_path, rel).exists()), 0)
        print(f"素材    {len(used_assets)} 张随 {args.delivery} 形态外链到 assets/，"
              f"约 {size / 1024 / 1024:.2f} MB")
    tpl = inline_assets(tpl, tpl_path, asset_mode, out_dir)

    if DATA_TAG not in tpl:
        raise SystemExit(f"模板里找不到数据占位 {DATA_TAG}，请检查 {tpl_path}")

    payload_data = dict(data)
    manifest = load_asset_manifest(tpl_path)
    if manifest:
        payload_data["_assets"] = resolve_asset_manifest(manifest, tpl_path,
                                                         asset_mode, out_dir)
    payload = json.dumps(payload_data, ensure_ascii=False, separators=(",", ":"))
    payload = payload.replace("</", "<\\/")      # 正文里的 </script> 会截断内嵌数据

    out_file = out_dir / out_name

    if external:
        core = _write_lazy_web(out_dir, data, payload_data)
        core_payload = json.dumps(core, ensure_ascii=False, separators=(",", ":"))
        core_payload = core_payload.replace("</", "<\\/")
        (out_dir / "atlas-web" / "core.js").write_text(
            "/* 由 scripts/build.py 生成，勿手改 */\n"
            "window.ATLAS_LAZY = true;\n"
            f"window.ATLAS_DATA = {core_payload};\n",
            encoding="utf-8", newline="\n")
        html = tpl.replace(
            DATA_TAG,
            '<script src="./atlas-web/manifest.js"></script>\n'
            '<script src="./atlas-web/core.js"></script>')
    else:
        inline = ("<script>\n/* 由 scripts/build.py 内嵌生成，勿手改 */\n"
                  f"window.ATLAS_DATA = {payload};\n</script>")
        html = tpl.replace(DATA_TAG, inline)

    # 顺手清掉旧外链数据，避免「到底读的是哪份」的歧义。
    stale_data = out_dir / "data.js"
    if stale_data.exists():
        stale_data.unlink()

    html = re.sub(r"<title>.*?</title>",
                  f"<title>{data['meta']['title']} · 小说设定地图集</title>",
                  html, count=1)

    # 占位没替换干净就直接失败，免得发出去的单文件缺图。
    if "__ASSET__:" in html:
        raise SystemExit("构建后有未替换的 __ASSET__: 占位，请检查模板里的图片路径")

    with book_lock(book):
        with open(out_file, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(html)

    # 旧版本默认写 atlas.html；留着它用户会分不清哪份最新。只提示，不删。
    legacy = out_dir / LEGACY_PAGE_NAME
    if legacy.exists() and legacy.resolve() != out_file.resolve():
        print(f"提示    同目录还有旧产物 {legacy.name}（{legacy.stat().st_size / 1024:.0f} KB，"
              "1.2.x 的默认名）；现在只出 index.html，可自行删除避免打开错文件")

    overdue = sum(1 for f in data.get("foreshadows") or [] if f.get("status") == "overdue")

    if args.json:
        sys.stdout = saved_stdout
        emit_json("build", book, 0,
                  output=str(out_file), size_bytes=out_file.stat().st_size,
                  delivery=args.delivery, template=str(tpl_path),
                  asset_mode=asset_mode, external=bool(external),
                  counts={"entities": len(data.get("entities") or []),
                          "chapters": len(data.get("chapters") or []),
                          "foreshadows": len(data.get("foreshadows") or []),
                          "overdue_foreshadows": overdue},
                  inline_assets={"count": _inline_stats["count"],
                                 "raw_bytes": _inline_stats["bytes"]},
                  legacy_atlas_html=str(legacy) if legacy.exists() else None)
        return 0

    print(f"模板    {tpl_path}")
    print(f"输出    {out_file}（{out_file.stat().st_size / 1024:.1f} KB，"
          f"{DELIVERY_LABELS[args.delivery]}）")
    if args.delivery == "assets":
        print("提示    素材未内联：分发时请连 assets/ 一起拷贝；要单文件用 --delivery single")
    if _inline_stats["count"]:
        files = "、".join(f"{name}({size / 1024:.0f}KB)"
                         for name, size in _inline_stats["files"])
        print(f"图片    内联 {_inline_stats['count']} 张 / "
              f"原始 {_inline_stats['bytes'] / 1024:.1f} KB"
              f"（base64 后约 {_inline_stats['bytes'] * 1.34 / 1024:.0f} KB）：{files}")
    print(f"内容    {data['meta']['title']} · {len(data.get('entities') or [])} 实体 · "
          f"{len(data.get('chapters') or [])} 章 · {len(data.get('foreshadows') or [])} 伏笔")
    if overdue:
        print(f"        其中 {overdue} 条伏笔已超期")
    return 0
