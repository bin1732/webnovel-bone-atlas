"""把 atlas/ 注入视图模板，产出 index.html。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _bootstrap  # noqa: E402,F401

from novel_atlas.cli.parser import add_json_flag  # noqa: E402
from novel_atlas.core.runtime import run_entry  # noqa: E402
from novel_atlas.core.contracts import DELIVERY_MODES  # noqa: E402

SCRIPT = "build"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="把 atlas/ 注入视图模板，产出 index.html")
    parser.add_argument("--book", required=True, metavar="DIR",
                        help="书目录（含 atlas/ / chapters/ / out/）")
    parser.add_argument("--out", metavar="OUT", help="输出目录（默认书目录本身）")
    parser.add_argument("--name", metavar="NAME",
                        help="输出文件名，默认 index.html（单页档案固定这一个名字）")
    parser.add_argument("--template", metavar="TEMPLATE",
                        help="单页档案的 HTML 模板（默认 template/viewer.html）")
    parser.add_argument("--delivery", choices=DELIVERY_MODES, default="single",
                        help="交付形态：single 单文件（默认）/ assets 素材外链 / link 数据外链")
    parser.add_argument("--with-anomalies", action="store_true",
                        help="注入\n<book>/anomalies.json：首页疑点卡片与疑点视图有数据"
                             "（地图等级始终计算，不依赖此开关）")
    parser.add_argument("--strict", action="store_true", help="把校验警告也视为失败")
    parser.add_argument("--skip-validate", action="store_true",
                        help="跳过构建前的 atlas 契约校验（仅用于临时预览）")
    parser.add_argument("--allow-stale", action="store_true",
                        help="atlas 比 out/batch-*.json 旧时仍构建（不推荐：页面会与批次不一致）")
    add_json_flag(parser)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    from novel_atlas.export.web import run_build
    return run_build(args, SCRIPT)


if __name__ == "__main__":
    raise SystemExit(run_entry(main, SCRIPT))
