"""境界相关文件的读写：扫描层、人工层与权威文件。"""

from __future__ import annotations

import json
from pathlib import Path

from novel_atlas.core.book import read_json
from novel_atlas.realms.frames import OVERRIDES_FILE, REALMS_FILE, SCAN_FILE
from novel_atlas.realms.synth import synthesize


def read_scan(book):
    target = Path(book) / SCAN_FILE
    if not target.is_file():
        raise SystemExit(f"缺少 {target}\n  先跑 realms.py --book <书目录> write")
    return json.loads(target.read_text(encoding="utf-8"))


def read_overrides(book):
    return read_json(Path(book) / OVERRIDES_FILE, {}) or {}


def write_synthesized(book, scan, overrides, pending=None):
    """合成权威文件；没有任何境界条目时不写文件。返回 ``(合成结果, 路径)``。"""
    out = synthesize(scan, overrides, pending)
    if not out["realms"]:
        return out, None
    target = Path(book) / REALMS_FILE
    target.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n",
                      encoding="utf-8")
    return out, target
