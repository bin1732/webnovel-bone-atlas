"""页面素材装配：定位工程根、读素材清单、把图片内联或外链、把样式与脚本拼回骨架。

装配分两条路：

- **占位替换**：骨架、样式、脚本里写的 ``__ASSET__:<路径>`` 在出页前换成可用的 ``src``；
- **清单注入**：清单里标了 ``web`` 的素材整份解析成 ``src``，随数据一起交给前端按 id 取用。

两条路共用同一个累加器，内联张数与原始字节数在构建汇报里给出。
"""

from __future__ import annotations

import base64
import json
import re
import shutil
from pathlib import Path

from novel_atlas.core.book import read_json


def _project_root() -> Path:
    """工程根：同时具备素材清单与脚本目录的最近一层。

    仓库布局与安装后的技能包布局都满足这个条件，所以不写死相对层级。
    """
    here = Path(__file__).resolve()
    for candidate in (here.parent, *here.parents):
        if (candidate / "atlas-kit" / "manifest.json").is_file() and (candidate / "scripts").is_dir():
            return candidate
    return Path.cwd()


ROOT = _project_root()


def _resource_root() -> Path:
    """素材包所在目录：安装布局在 ``assets/`` 下，其余在根下。"""
    here = Path(__file__).resolve()
    for candidate in (here.parent, *here.parents):
        if (candidate / "assets" / "atlas-kit" / "manifest.json").is_file():
            return candidate / "assets"
        if (candidate / "atlas-kit" / "manifest.json").is_file():
            return candidate
    return ROOT / "atlas-kit"


RESOURCE_ROOT = _resource_root()


def template_path(explicit=None) -> Path:
    """页面模板路径：安装布局在 ``assets/template``，其余在根下。"""
    if explicit:
        return Path(explicit)
    for candidate in (RESOURCE_ROOT / "template" / "viewer.html",
                      ROOT / "template" / "viewer.html"):
        if candidate.is_file():
            return candidate
    return ROOT / "template" / "viewer.html"

# 骨架里的三处占位：数据入口、样式、交互脚本。
DATA_TAG = '<script src="./data.js"></script>'
CSS_TAG = "/*__ATLAS_CSS__*/"
JS_TAG = "/*__ATLAS_JS__*/"

# 图片占位形如 __ASSET__:resource_terrain_peak_01.webp。
ASSET_RE = re.compile(r"__ASSET__:([A-Za-z0-9_./-]+)")

# 入口脚本若保留模块占位，构建时按文件名顺序把同目录的模块拼进去。
VIEWER_MODULE_TAG = "// __VIEWER_MODULES__"

MIME = {
    ".webp": "image/webp",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".svg": "image/svg+xml",
    ".gif": "image/gif",
}

# 进程级累加器：一次构建内联了多少张、原始字节多少、分别是哪些文件。
_inline_stats: dict = {"count": 0, "bytes": 0, "files": []}


def asset_source(tpl_path: Path, rel: str) -> Path:
    """占位路径到磁盘文件：``resource_`` 开头的读素材包，其余读模板旁的 assets/。"""
    if rel.startswith("resource_"):
        return RESOURCE_ROOT / "atlas-kit" / rel
    return tpl_path.parent / "assets" / rel


def load_asset_manifest(tpl_path: Path) -> dict:
    """素材清单是唯一来源；模板旁有就用模板旁的，否则回落到工程根。"""
    for candidate in (tpl_path.parent / "atlas-kit" / "manifest.json",
                      RESOURCE_ROOT / "atlas-kit" / "manifest.json"):
        if candidate.exists():
            return read_json(candidate)
    return {}


def _read_image(src: Path, rel: str) -> str:
    """读一张图并编码成 data URI，同时计入内联统计（按清单里的相对名记）。"""
    mime = MIME.get(src.suffix.lower())
    if not mime:
        raise SystemExit(f"不认识的图片格式 {src.suffix}（{src}）")
    raw = src.read_bytes()
    _inline_stats["count"] += 1
    _inline_stats["bytes"] += len(raw)
    _inline_stats["files"].append((rel, len(raw)))
    return f"data:{mime};base64," + base64.b64encode(raw).decode("ascii")


def _link_image(src: Path, rel: str, out_dir: Path | None) -> str:
    """外链形态：把素材拷到输出目录，返回相对路径。"""
    if out_dir is None:
        raise SystemExit("link 模式必须提供 out_dir")
    dst = out_dir / "assets" / rel
    if not dst.exists():
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
    return f"assets/{rel}"


def resolve_asset_manifest(manifest: dict, tpl_path: Path, mode: str, out_dir: Path) -> dict:
    """把清单里 ``web`` 的素材解析成 ``src``；非网页素材不带路径。

    解析结果是一份独立副本，不改调用方手里的清单。
    """
    resolved = json.loads(json.dumps(manifest))
    for entry in (resolved.get("assets") or []) + (resolved.get("support_assets") or []):
        if not entry.get("web"):
            entry.pop("src", None)
            continue
        rel = entry.get("file") or ""
        src = asset_source(tpl_path, rel)
        if not src.exists():
            raise SystemExit(f"清单素材不存在：{rel}（{src}）")
        entry["src"] = (_link_image(src, rel, out_dir) if mode == "link"
                        else _read_image(src, rel))
    return resolved


def inline_images(text: str, tpl_path: Path, mode: str = "inline",
                  out_dir: Path | None = None) -> str:
    """把文本里的 ``__ASSET__:<路径>`` 换成可用的 ``src``。"""
    def replace(match: "re.Match[str]") -> str:
        rel = match.group(1)
        src = asset_source(tpl_path, rel)
        if not src.exists():
            raise SystemExit(f"找不到占位图片 {rel}（应在 atlas-kit/resource/ 或 "
                             f"{tpl_path.parent / 'assets'} 下）")
        if mode == "link":
            return _link_image(src, rel, out_dir)
        return _read_image(src, rel)

    return ASSET_RE.sub(replace, text)


def load_viewer_source(tpl_path: Path) -> str:
    """读交互脚本；入口留了模块占位就按文件名顺序拼入同目录模块。"""
    entry = tpl_path.parent / "viewer.js"
    if not entry.exists():
        raise SystemExit(f"找不到交互源 {entry}")
    source = entry.read_text(encoding="utf-8")
    if VIEWER_MODULE_TAG not in source:
        return source
    modules = sorted(p for p in tpl_path.parent.glob("*.js") if p.name != "viewer.js")
    if not modules:
        raise SystemExit(f"入口含模块占位，但 {tpl_path.parent} 下没有模块 .js")
    body = "\n\n".join(p.read_text(encoding="utf-8") for p in modules)
    return source.replace(VIEWER_MODULE_TAG, body, 1)


def inline_assets(tpl: str, tpl_path: Path, mode: str = "inline",
                  out_dir: Path | None = None) -> str:
    """把模板目录里的样式与交互脚本装配好，内联回骨架。"""
    if CSS_TAG in tpl:
        css_path = tpl_path.parent / "viewer.css"
        if not css_path.exists():
            raise SystemExit(f"找不到样式源 {css_path}")
        css = css_path.read_text(encoding="utf-8")
        tpl = tpl.replace(CSS_TAG, inline_images(css, tpl_path, mode, out_dir), 1)
    if JS_TAG in tpl:
        js = load_viewer_source(tpl_path)
        tpl = tpl.replace(JS_TAG, inline_images(js, tpl_path, mode, out_dir), 1)
    return inline_images(tpl, tpl_path, mode, out_dir)
