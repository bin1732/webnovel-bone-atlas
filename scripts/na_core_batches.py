"""批次文件读取：只负责找到、解析批次文件。"""

from __future__ import annotations

import json
from pathlib import Path


def load_batches(directory, allow_empty: bool = False):
    """读取目录下所有批次文件，返回 ``[(文件名, JSON 对象)]``。

    ``allow_empty=True`` 供只想「看一眼当前目录」的只读命令使用（写第 1 批之前
    就要跑一次，此时还没有任何批次）。必须拿到数据的入口保持默认：空目录直接报错，
    避免产出空档案。
    """
    files = sorted(Path(directory).glob("batch-*.json"))
    if not files:
        if allow_empty:
            return []
        raise SystemExit(f"{directory} 下没有 batch-*.json")
    batches = []
    for item in files:
        if item.name.endswith(".failed.json"):
            continue
        try:
            batches.append((item.name, json.loads(item.read_text(encoding="utf-8"))))
        except json.JSONDecodeError as error:
            print(f"  ⚠ 跳过 {item.name}：JSON 解析失败（{error}）")
    if not batches and not allow_empty:
        raise SystemExit(f"{directory} 下没有可用的 batch-*.json")
    return batches
