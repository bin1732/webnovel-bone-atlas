"""伏笔：内容归并、提及轨迹并入、派生状态重算。"""

from __future__ import annotations

import json
from pathlib import Path

from novel_atlas.core.book import CONFIDENCE_OF, CONFIDENCE_RANK
from novel_atlas.core.names import norm, sim
from novel_atlas.foreshadow_rules import expected_status, threshold

MERGE_THRESHOLD = 0.62
SAME_CONTENT_THRESHOLD = 0.92
DEFAULT_IMPORTANCE = 0.5
MENTIONS_FILE = "mentions.json"


def merge_foreshadows(batches, taken_ids=None, with_map=False):
    """按内容相似度归并同一条伏笔；标识保证全局唯一。

    ``with_map=True`` 时多返回标识映射（批次里写的标识 → 最终标识），供章节的
    首现登记重映射。同一标识落到两条不同内容上时，映射取先出现的那条——这种输入
    本身指不清，由跨批检查报出来，这里不猜。
    """
    pool = []
    landed = []          # 每个条目收到的原始标识，按批次顺序
    for _, batch in batches:
        for foreshadow in batch.get("foreshadows", []):
            content = foreshadow.get("content", "")
            duplicate = None
            for index, existing in enumerate(pool):
                score = sim(content, existing.get("content", ""))
                if score <= MERGE_THRESHOLD:
                    continue
                # 线索不同时先不合并，避免把两条并行的坑揉成一条；
                # 但文字几乎一模一样时，线索标签不同也视为同一条
                if (score < SAME_CONTENT_THRESHOLD and foreshadow.get("thread")
                        and existing.get("thread")
                        and norm(foreshadow["thread"]) != norm(existing["thread"])):
                    continue
                duplicate = index
                break
            if duplicate is not None:
                existing = pool[duplicate]
                landed[duplicate].append(foreshadow.get("id"))
                if len(foreshadow.get("note") or "") > len(existing.get("note") or ""):
                    existing["note"] = foreshadow["note"]
                if foreshadow.get("payoff_ch") and not existing.get("payoff_ch"):
                    existing["payoff_ch"] = foreshadow["payoff_ch"]
                    existing["payoff_evidence"] = foreshadow.get("payoff_evidence")
                existing["importance"] = max(existing.get("importance") or DEFAULT_IMPORTANCE,
                                             foreshadow.get("importance") or DEFAULT_IMPORTANCE)
                # 置信度与重要度相反：取最差一档，别让高置信盖掉低置信
                confidence = CONFIDENCE_RANK.get(foreshadow.get("confidence"))
                if confidence is not None:
                    previous = CONFIDENCE_RANK.get(existing.get("confidence"),
                                                   CONFIDENCE_RANK["high"])
                    existing["confidence"] = CONFIDENCE_OF[min(confidence, previous)]
            else:
                pool.append(dict(foreshadow))
                landed.append([foreshadow.get("id")])

    taken = set(taken_ids or ())
    out, id_map = [], {}
    for index, foreshadow in enumerate(pool, 1):
        base = foreshadow.get("id") or f"f_{index:03d}"
        final, suffix = base, 2
        while final in taken:
            final = f"{base}_{suffix}"
            suffix += 1
        taken.add(final)
        foreshadow["id"] = final
        out.append(foreshadow)
        # 先出现的占位，与实体标识映射的顺序口径一致
        id_map.setdefault(final, final)
        for old in landed[index - 1]:
            if isinstance(old, str) and old:
                id_map.setdefault(old, final)
    if with_map:
        return out, id_map
    return out


def attach_mentions(root, foreshadows):
    """把提及轨迹并入伏笔（若已跑过提及追踪）。

    有它之后，超期判定从「埋了多少章」升级为「多久没被提及」：埋得早但一直在提的
    主线不会被误报，埋下就再没管的才会。
    """
    target = Path(root) / MENTIONS_FILE
    if not target.exists():
        return 0
    try:
        mentions = json.loads(target.read_text(encoding="utf-8"))
    except Exception as error:  # noqa: BLE001
        print(f"  ⚠ mentions.json 解析失败：{error}")
        return 0
    attached = 0
    for foreshadow in foreshadows:
        record = mentions.get(foreshadow.get("id"))
        if not record:
            continue
        foreshadow["last_mention_ch"] = record.get("last_mention_ch")
        foreshadow["keywords"] = record.get("keywords") or []
        attached += 1
    return attached


def apply_status(data):
    """按契约的派生规则重算伏笔状态（存储值不可信）。

    阈值按**已分析到的章数**算，而不是全书总章数：只拆了前一部分时，
    用全书章数做阈值会让所有坑永远不超期。

    判定优先看沉默时长，没有提及数据时退回埋设章：「埋了很久但一直在提」的
    伏笔不算超期，那是有意经营的长线。
    """
    meta = data["meta"]
    live = max((chapter["ch"] for chapter in data["chapters"]), default=0)
    total = meta.get("chapters") or live
    limit = threshold(live, total)
    changed = 0
    for foreshadow in data["foreshadows"]:
        if foreshadow.get("status") == "dropped":
            continue                      # 唯一允许人工标注的状态
        payoff = foreshadow.get("payoff_ch")
        if payoff is not None and payoff < (foreshadow.get("plant_ch") or 0):
            foreshadow["payoff_ch"] = None   # 回收早于埋设，按未回收处理
        expected = expected_status(foreshadow, live, limit)
        if foreshadow.get("status") != expected:
            foreshadow["status"] = expected
            changed += 1
    return limit, changed
