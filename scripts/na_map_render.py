"""地图入口的执行体：底件状态、审计、节点播种、证据分级与构建。"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from novel_atlas.core.book import book_of, read_json
from novel_atlas.core.store import ALL_DOMAINS, AtlasStore, write_atlas
from novel_atlas.cutoff import filter_data
from novel_atlas.map.audit import audit_data
from novel_atlas.map.context import atlas_asset_ids, find_project_root
from novel_atlas.map.levels import compute_map_levels
from novel_atlas.map.seed import seed_nodes

NEEDS_BOOK = {"audit", "seed", "levels", "build"}
STAT_WIDTH = 13


def print_audit(report: dict, as_json: bool) -> None:
    """审计结果：结构化输出或人读清单。"""
    if as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return
    for key, value in report["stats"].items():
        print(f"  {key:<{STAT_WIDTH}} {value}")
    for message in report["warnings"]:
        print(f"  ! {message}")
    for message in report["errors"]:
        print(f"  x {message}")
    verdict = "通过" if not report["errors"] else "失败"
    print(f"  {'结果':<{STAT_WIDTH}} {verdict} · 警告 {len(report['warnings'])}"
          f" / 错误 {len(report['errors'])}")


def _run_project_script(root: Path, script: str, extra: list[str]) -> None:
    path = root / script
    if not path.is_file():
        raise SystemExit(f"找不到项目脚本：{path}")
    command = [sys.executable, str(path), *extra]
    print("  $ " + " ".join(command))
    subprocess.run(command, check=True, cwd=str(root))


def _cmd_info(args) -> int:
    root = find_project_root(args.project_root)
    asset_ids, support_ids = atlas_asset_ids(root)
    print(f"project      {root}")
    print(f"atlas-kit    {len(asset_ids)} web assets（含 {len(support_ids)} 个 support/role）")
    print(f"viewer       {root / 'template' / 'viewer.js'}")
    print(f"build        {root / 'scripts' / 'build.py'}")
    return 0


def _cmd_audit(args) -> int:
    root = find_project_root(args.project_root)
    report = audit_data(AtlasStore(book_of(args.book), needs=ALL_DOMAINS).data, root)
    print_audit(report, args.json)
    if report["errors"]:
        raise SystemExit(1)
    return 0


def _cmd_levels(args) -> int:
    root = find_project_root(args.project_root)
    data = AtlasStore(book_of(args.book), needs=ALL_DOMAINS).data
    if args.cutoff:
        data = filter_data(data, args.cutoff)
    print(json.dumps(compute_map_levels(data), ensure_ascii=False, indent=2))
    return 0


def _cmd_seed(args) -> int:
    root = find_project_root(args.project_root)
    book = book_of(args.book)
    data = AtlasStore(book, needs=ALL_DOMAINS).data
    layout = data.get("map_layout")
    if not isinstance(layout, dict):
        raise SystemExit("没有 map_layout：先按地图文档写地图骨架，再 seed")
    try:
        levels = tuple(int(item) for item in args.levels.split(",") if item.strip())
    except ValueError:
        raise SystemExit("--levels 写法应是 2 或 2,3")
    known = {region.get("layer") for region in layout.get("regions") or [] if region.get("layer")}
    known |= {node.get("layer") for node in layout.get("nodes") or [] if node.get("layer")}
    if args.layer and args.layer not in known:
        raise SystemExit(f"--layer 不是当前地图层：{args.layer}；现有层：{', '.join(sorted(known))}")
    added, skipped = seed_nodes(data, levels, args.layer or None)

    if args.json:
        print(json.dumps({
            "levels": list(levels), "layer": args.layer or None,
            "added": added,
            "skipped": [{"place": place_id, "reason": why} for place_id, why in skipped],
        }, ensure_ascii=False, indent=2))
    else:
        print(f"seed：新增 {len(added)} 个节点 · 跳过 {len(skipped)} 个"
              f"（levels={args.levels}{'，layer=' + args.layer if args.layer else ''}）")
        for node in added:
            print(f"  + {node['place']:<24} ({node['x']}, {node['y']}) layer={node['layer']}")
        for place_id, why in skipped:
            print(f"  - {place_id:<24} {why}")

    if args.apply and added:
        layout.setdefault("nodes", []).extend(added)
        target = write_atlas(book, data)
        spatial = book / "spatial.json"
        if spatial.is_file():
            document = read_json(spatial)
            source_layout = document.get("map_layout")
            if isinstance(source_layout, dict):
                source_layout.setdefault("nodes", []).extend(added)
                spatial.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n",
                                   encoding="utf-8")
                print(f"  写入 {spatial}")
        print(f"  写入 {target}")
    elif args.apply:
        print("  没有需要补的节点")
    return 0


def _cmd_build(args) -> int:
    root = find_project_root(args.project_root)
    book = book_of(args.book)
    out_dir = Path(args.out) if args.out else book
    if not out_dir.is_absolute():
        out_dir = (Path.cwd() / out_dir).resolve()

    data = AtlasStore(book, needs=ALL_DOMAINS).data
    report = audit_data(data, root)
    print_audit(report, False)
    if report["errors"]:
        raise SystemExit("审计失败，未构建。")
    if data.get("map_layout") is None:
        print(f"  {'提示':<{STAT_WIDTH}} 没有 map_layout，构建的是拓扑回退页；"
              "要地图先补 map_layout")

    out_dir.mkdir(parents=True, exist_ok=True)
    name = args.name
    _run_project_script(root, "scripts/build.py",
                        ["--book", str(book), "--out", str(out_dir), "--name", name,
                         "--delivery", args.delivery])
    output = out_dir / name
    if not output.is_file():
        raise SystemExit(f"构建结束但找不到产物：{output}")
    print(f"  output       {output}")
    print(f"  bytes        {output.stat().st_size:,}")
    return 0


def run_atlas_map(args, script: str, parser=None) -> int:
    """地图入口的执行体。"""
    command = args.command
    if command in NEEDS_BOOK and not getattr(args, "book", None):
        message = "--book 需要书目录，例如 --book output/某书（info 子命令不需要）"
        if parser is not None:
            parser.error(message)
        raise SystemExit(message)
    if command == "info":
        return _cmd_info(args)
    if command == "audit":
        return _cmd_audit(args)
    if command == "levels":
        return _cmd_levels(args)
    if command == "seed":
        return _cmd_seed(args)
    return _cmd_build(args)
