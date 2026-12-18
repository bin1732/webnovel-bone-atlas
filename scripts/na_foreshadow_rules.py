"""伏笔超期规则：所有入口共用同一套阈值与状态派生。

页面模板是浏览器运行时，无法直接引用本模块；它的同公式实现仍在模板里，
修改规则时必须同步两边。
"""

from __future__ import annotations

SILENCE_BASE_CHAPTERS = 50
SILENCE_SPAN_RATIO = 0.15


def threshold(live, total):
    """阈值 = 已分析章数的一成五，且不低于 50 章；未分析时退回全书章数。"""
    span = live if live else (total or 0)
    return max(SILENCE_BASE_CHAPTERS, int(span * SILENCE_SPAN_RATIO))


def expected_status(foreshadow, live, threshold_chapters):
    """按契约派生状态；``dropped`` 是唯一允许人工保留的覆盖值。"""
    if foreshadow.get("status") == "dropped":
        return "dropped"
    if foreshadow.get("evergreen"):
        return "planted"   # 常驻设定不进超期统计
    payoff = foreshadow.get("payoff_ch")
    if payoff and payoff != foreshadow.get("plant_ch"):
        return "paid"
    # 看沉默时长：埋了很久但一直在提的长线，不算超期
    last = foreshadow.get("last_mention_ch") or foreshadow.get("plant_ch") or 0
    return "overdue" if live - last > threshold_chapters else "planted"
