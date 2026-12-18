"""人工合并结论的读取：合并白名单、拆分黑名单、主记录指定。"""

from __future__ import annotations


def split_map(overrides: dict) -> dict:
    """拆分表转成双向：任一侧写了对方都算禁止合并。"""
    split = {}
    for one, others in (overrides.get("split") or {}).items():
        split.setdefault(one, set()).update(others)
        for other in others:
            split.setdefault(other, set()).add(one)
    return split


def merge_pairs(overrides: dict) -> list:
    """合并白名单里只有长度为 2 的对是有意义的。"""
    return [pair for pair in (overrides.get("merge") or []) if len(pair) == 2]


def canonical_map(overrides: dict) -> dict:
    """主记录指定表。"""
    return overrides.get("canonical") or {}
