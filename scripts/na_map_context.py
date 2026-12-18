"""项目根定位与素材清单：地图相关脚本的公共入口。"""

from __future__ import annotations

import os
from pathlib import Path

from novel_atlas.core.book import read_json

ROOT_HINT = ("找不到 拆书画骨 项目根：需要同时包含 atlas-kit/manifest.json、"
             "atlas-kit/resource_*.webp 与 scripts/build.py。\n"
             "也可设置 NOVEL_ATLAS_ROOT=<项目根>。")


def find_project_root(explicit=None) -> Path:
    """定位项目根：显式路径、环境变量、当前目录依次尝试，再逐级向上找。"""
    candidates = []
    if explicit:
        candidates.append(Path(explicit))
    env = os.environ.get("NOVEL_ATLAS_ROOT")
    if env:
        candidates.append(Path(env))
    candidates.append(Path.cwd())
    for candidate in candidates:
        candidate = candidate.expanduser().resolve()
        for base in [candidate, *candidate.parents]:
            if not (base / "scripts" / "build.py").is_file():
                continue
            for kit_dir in (base / "atlas-kit", base / "assets" / "atlas-kit"):
                if ((kit_dir / "manifest.json").is_file()
                        and any(kit_dir.glob("resource_*.webp"))):
                    return base
    raise SystemExit(ROOT_HINT)


def asset_root(root: Path) -> Path:
    """素材包所在目录，兼容工程布局与安装布局。"""
    candidate = Path(root) / "assets" / "atlas-kit"
    if (candidate / "manifest.json").is_file():
        return candidate
    return Path(root) / "atlas-kit"


def atlas_asset_ids(root: Path) -> tuple[set, set]:
    """返回 ``(全部网页素材标识, 辅助或带角色素材标识)``。"""
    kit = read_json(asset_root(root) / "manifest.json")
    web = [item for item in (kit.get("assets", []) + kit.get("support_assets", []))
           if item.get("web")]
    asset_ids = {item["id"] for item in web}
    support_ids = {item["id"] for item in web
                   if item.get("type") == "support" or item.get("role")}
    return asset_ids, support_ids
