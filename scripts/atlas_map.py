"""拆书画骨 地图渲染 skill。

只做三件事：审计 map_layout / atlas、输出 M0–M4 证据等级、调用项目构建脚本出单页页。
不生成像素地图，不猜证据坐标，不替代档案校验。示意 2D 的节点坐标可以按包含关系
自动摆放，但必须避让建筑与标签。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _bootstrap  # noqa: E402,F401
from novel_atlas.core.runtime import run_entry  # noqa: E402

from novel_atlas.core.contracts import DELIVERY_MODES  # noqa: E402

SCRIPT = "atlas_map"

DEFAULT_OUTPUT_NAME = "index.html"
DEFAULT_SEED_LEVELS = "2"

SUBCOMMANDS = (
    ("info", "检查项目根与底件状态", False),
    ("audit", "审计 map_layout / atlas", True),
    ("seed", "从 places 给已有地图层补缺失节点（默认只预览）", True),
    ("levels", "输出 M0–M4 地图证据等级", True),
    ("build", "审计后构建单页页面", True),
)


def _add_book(parser: argparse.ArgumentParser, *, required: bool = False,
              help_text: str | None = None, hidden: bool = False) -> None:
    """顶层与子命令都能接 ``--book``：写在子命令前后都可用。

    子命令上的那份不显示在帮助里，也不覆盖顶层已解析的值。
    """
    parser.add_argument("--book", required=required, metavar="DIR",
                        default=None if not hidden else argparse.SUPPRESS,
                        help=argparse.SUPPRESS if hidden else help_text)


def build_parser() -> argparse.ArgumentParser:
    """只建 parser，不解析参数；供外部按参数骨架反射。"""
    parser = argparse.ArgumentParser(description="拆书画骨 地图渲染 skill")
    parser.add_argument("--project-root", default=None, metavar="PROJECT_ROOT",
                        help="拆书画骨 项目根（含 atlas-kit / scripts）")
    # 顶层不能强制书目录：info 子命令不需要，改由分发时按子命令标注检查。
    _add_book(parser, help_text="书目录（含 atlas/）；info 子命令不需要")

    subparsers = parser.add_subparsers(dest="command", required=True)
    for name, help_text, needs_book in SUBCOMMANDS:
        sub = subparsers.add_parser(name, help=help_text)
        if not needs_book:
            continue
        _add_book(sub, hidden=True)
        if name == "audit":
            sub.add_argument("--json", action="store_true", help="输出 JSON")
        elif name == "seed":
            sub.add_argument("--levels", default=DEFAULT_SEED_LEVELS,
                             help="要补的 level，逗号分隔，默认 2")
            sub.add_argument("--layer", default="",
                             help="只补指定地图层 id；默认所有当前层")
            sub.add_argument("--apply", action="store_true",
                             help="写入 atlas/spatial.json 与源 spatial.json（存在时）")
            sub.add_argument("--json", action="store_true", help="输出 JSON")
        elif name == "levels":
            sub.add_argument("--cutoff", type=int, default=None,
                             help="按第 N 章截断后再分级")
        elif name == "build":
            sub.add_argument("--out", default="", metavar="OUT", help="输出目录（默认书目录）")
            sub.add_argument("--name", default=DEFAULT_OUTPUT_NAME, metavar="NAME",
                             help="输出文件名，默认 index.html（单页档案固定这一个名字）")
            sub.add_argument("--delivery", choices=DELIVERY_MODES, default="single",
                             help="交付形态：single 单文件（默认）/ assets 素材外链 / link 数据外链")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    from novel_atlas.map.render import run_atlas_map
    return run_atlas_map(args, SCRIPT, parser)


if __name__ == "__main__":
    raise SystemExit(run_entry(main, SCRIPT))
