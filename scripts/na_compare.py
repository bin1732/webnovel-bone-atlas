"""两本书横向对比：节奏、伏笔与设定规模。

产出三份：指标对照表（人读）、机器可读的指标与差值、并排条形图页面。
两本书的档案版本必须一致，否则口径不同，比出来的数字没有意义。
"""

from __future__ import annotations

import json
import statistics
from collections import Counter
from pathlib import Path

from novel_atlas.core.book import book_of
from novel_atlas.core.store import ALL_DOMAINS, AtlasStore
from novel_atlas.foreshadow_rules import expected_status, threshold

DEFAULT_OUT = "output/_compare/"

ROWS = [
    ("章末钩子率", "hook_rate"),
    ("爽点间隔（章）", "thrill_gap"),
    ("平均章字数", "avg_words"),
    ("平均章节张力", "avg_tension"),
    ("伏笔回收率", "paid_rate"),
    ("伏笔超期率", "overdue_rate"),
    ("境界层数", "realms"),
    ("主要角色数", "characters"),
    ("关系数", "relations"),
    ("关系密度", "density"),
    ("势力数", "groups"),
    ("设定密度（/万字）", "setting_density"),
    ("主角升级间隔（章）", "level_gap"),
]

RATE_KEYS = ("hook_rate", "paid_rate", "overdue_rate")
ONE_DECIMAL_KEYS = ("setting_density", "avg_tension", "thrill_gap",
                    "level_gap", "avg_words")

PAGE_STYLE = """
body{margin:0;padding:40px 24px;background:#FAF9F5;color:#2B2A26;
  font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif}
h1{font-size:22px;font-weight:500;text-align:center}
p.sub{text-align:center;color:#8A8578;font-size:12px;margin-top:8px}
table{width:min(880px,100%);margin:28px auto;border-collapse:collapse;font-size:13px}
th,td{padding:10px 8px;border-bottom:1px solid #E3DFD5;vertical-align:middle}
th{width:150px;text-align:left;font-weight:400;color:#6B675E}
.bar{position:relative;background:#F2EFE7;height:20px;border-radius:3px;overflow:hidden}
th + td .bar i{background:#A6314A}
td + td .bar i{background:#3D6B7D}
.bar i{position:absolute;inset:0 auto 0 0;opacity:.25}
.bar span{position:relative;padding-left:7px;line-height:20px;font-size:12px}
.foot{text-align:center;color:#9A9488;font-size:11px;margin-top:24px}
"""


def metrics(data: dict) -> dict:
    """从一份档案算出全部对比指标。"""
    meta = data.get("meta") or {}
    chapters = data.get("chapters") or []
    live = max((chapter.get("ch") or 0 for chapter in chapters), default=0)
    limit = threshold(live, meta.get("chapters") or 0)

    hooks = sum(1 for chapter in chapters if chapter.get("hook"))
    words = [chapter.get("words") or 0 for chapter in chapters if chapter.get("words")]
    tension = [chapter.get("tension") for chapter in chapters
               if isinstance(chapter.get("tension"), (int, float))]
    thrills = sorted(chapter["ch"] for chapter in chapters if chapter.get("emotion") == "爽")
    gaps = [right - left for left, right in zip(thrills, thrills[1:])]

    entities = data.get("entities") or []
    characters = [entity for entity in entities if entity.get("type") == "character"]
    relations = data.get("relations") or []
    degree = Counter()
    for relation in relations:
        degree[relation.get("s")] += 1
        degree[relation.get("t")] += 1

    foreshadows = data.get("foreshadows") or []
    states = Counter(expected_status(item, live, limit) for item in foreshadows)

    # 主角取关系最多的角色，用他的战力时间线估算升级速度。
    lead = max(characters, key=lambda entity: degree[entity["id"]], default=None)
    history = (lead or {}).get("power_history") or []
    level_gap = (statistics.mean([right["ch"] - left["ch"]
                                  for left, right in zip(history, history[1:])])
                 if len(history) >= 2 else None)

    return {
        "title": meta.get("title") or "?",
        "schema": meta.get("schema_version"),
        "chapters": len(chapters),
        "chapters_total": meta.get("chapters") or 0,
        "complete": len(chapters) >= (meta.get("coverage") or {}).get("chapters_done", 0),
        "chars": meta.get("chars") or sum(words),
        "hook_rate": hooks / len(chapters) if chapters else None,
        "thrill_gap": statistics.median(gaps) if gaps else None,
        "avg_words": sum(words) / len(words) if words else None,
        "avg_tension": sum(tension) / len(tension) if tension else None,
        "realms": len(data.get("realms") or []),
        "characters": len(characters),
        "relations": len(relations),
        "density": len(relations) / len(characters) if characters else None,
        "groups": len({entity.get("group") for entity in entities if entity.get("group")}),
        "setting_density": ((len(data.get("places") or []) + len(data.get("concepts") or []))
                            / ((meta.get("chars") or 1) / 10000)),
        "foreshadows": len(foreshadows),
        "paid_rate": states["paid"] / len(foreshadows) if foreshadows else None,
        "overdue_rate": states["overdue"] / len(foreshadows) if foreshadows else None,
        "level_gap": level_gap,
    }


def fmt(key: str, value) -> str:
    """指标的展示口径：比率按百分比，密度按小数，其余按千分位。"""
    if value is None:
        return "—"
    if key in RATE_KEYS:
        return f"{value:.0%}"
    if key in ONE_DECIMAL_KEYS:
        return f"{value:.1f}"
    if key == "density":
        return f"{value:.2f}"
    return f"{value:,}" if isinstance(value, int) else str(value)


def delta(key: str, left, right) -> str:
    """差值：比率按百分点，其余按两位小数。"""
    if left is None or right is None:
        return "—"
    difference = right - left
    if key in RATE_KEYS:
        return f"{difference * 100:+.1f}pp"
    return f"{difference:+.2f}"


def conclusion(left: dict, right: dict) -> list[str]:
    """把指标差翻成几句可读结论。"""
    lines = []
    if left["hook_rate"] is not None and right["hook_rate"] is not None:
        if abs(left["hook_rate"] - right["hook_rate"]) > 0.03:
            better = left if left["hook_rate"] > right["hook_rate"] else right
            lines.append(f"钩子率：**{better['title']}** 高 "
                         f"{abs(left['hook_rate'] - right['hook_rate']):.0%}，"
                         f"章末留人的能力强一些。")
    if left["paid_rate"] is not None and right["paid_rate"] is not None:
        if abs(left["paid_rate"] - right["paid_rate"]) > 0.05:
            better = left if left["paid_rate"] > right["paid_rate"] else right
            lines.append(f"伏笔：**{better['title']}** 回收率高 "
                         f"{abs(left['paid_rate'] - right['paid_rate']):.0%}；"
                         f"{'另一本' if better is left else left['title']} 的坑更可能烂尾。")
    if left["density"] and right["density"]:
        looser = left if left["density"] < right["density"] else right
        lines.append(f"关系密度：**{looser['title']}** 更松"
                     f"（{fmt('density', looser['density'])}），人物之间还没织起来。")
    if not left["complete"] or not right["complete"]:
        lines.append("**注意**：至少一本是部分章节的抽样，节奏指标只能看趋势，不能当全书结论。")
    return lines


def _write_markdown(out: Path, left: dict, right: dict, table: list[str]) -> None:
    body = [f"## {left['title']} vs {right['title']}", "",
            f"> {left['chapters']} 章（全书 {left['chapters_total']}） · "
            f"{right['chapters']} 章（全书 {right['chapters_total']}） · schema 2.0", ""]
    body += table + [""]
    findings = conclusion(left, right)
    if findings:
        body += ["**结论**", ""] + findings + [""]
    (out / "metrics.md").write_text("\n".join(body), encoding="utf-8")


def _write_page(out: Path, left: dict, right: dict) -> None:
    body_rows = []
    for label, key in ROWS:
        value_a, value_b = left[key], right[key]
        ceiling = max([value for value in (value_a, value_b)
                       if isinstance(value, (int, float)) and value is not None] or [1])

        def bar(value, text):
            width = 0 if value is None or not ceiling else min(100, value / ceiling * 100)
            return (f'<div class="bar"><i style="width:{width:.1f}%"></i>'
                    f"<span>{text}</span></div>")

        body_rows.append(f"<tr><th>{label}</th><td>{bar(value_a, fmt(key, value_a))}</td>"
                         f"<td>{bar(value_b, fmt(key, value_b))}</td></tr>")
    page = f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{left['title']} vs {right['title']}</title>
<style>{PAGE_STYLE}</style></head><body>
<h1>{left['title']} <span style="color:#A6314A">vs</span> {right['title']}</h1>
<p class="sub">{left['chapters']} 章 / {right['chapters']} 章 · schema {left['schema']} / {right['schema']}</p>
<table>{"".join(body_rows)}</table>
<p class="foot">由 拆书画骨 compare.py 生成 · 指标口径见 references/schema.md</p>
</body></html>"""
    (out / "compare.html").write_text(page, encoding="utf-8")


def run_compare(args, script: str) -> int:
    """对比入口的执行体。"""
    left = AtlasStore(book_of(args.book_a), needs=ALL_DOMAINS).data
    right = AtlasStore(book_of(args.book_b), needs=ALL_DOMAINS).data
    schema_a = (left.get("meta") or {}).get("schema_version")
    schema_b = (right.get("meta") or {}).get("schema_version")
    if schema_a != schema_b:
        raise SystemExit(f"schema 版本不一致（{schema_a or '缺失'} vs {schema_b or '缺失'}），"
                         "先转换再比")

    metrics_a, metrics_b = metrics(left), metrics(right)
    out = Path(args.out or DEFAULT_OUT)
    out.mkdir(parents=True, exist_ok=True)

    table = ["| 指标 | %s | %s | 差异 |" % (metrics_a["title"], metrics_b["title"]),
             "|---|---:|---:|---:|"]
    for label, key in ROWS:
        table.append(f"| {label} | {fmt(key, metrics_a[key])} | {fmt(key, metrics_b[key])} | "
                     f"{delta(key, metrics_a[key], metrics_b[key])} |")
    _write_markdown(out, metrics_a, metrics_b, table)

    diff = {"a": metrics_a, "b": metrics_b,
            "rows": [{"label": label, "key": key,
                      "a": metrics_a[key], "b": metrics_b[key],
                      "delta": delta(key, metrics_a[key], metrics_b[key])}
                     for label, key in ROWS]}
    (out / "diff.json").write_text(json.dumps(diff, ensure_ascii=False, indent=2),
                                   encoding="utf-8")

    _write_page(out, metrics_a, metrics_b)

    print(f"A {metrics_a['title']}：{metrics_a['chapters']} 章 / "
          f"{metrics_a['characters']} 角色 / 钩子率 {fmt('hook_rate', metrics_a['hook_rate'])}")
    print(f"B {metrics_b['title']}：{metrics_b['chapters']} 章 / "
          f"{metrics_b['characters']} 角色 / 钩子率 {fmt('hook_rate', metrics_b['hook_rate'])}")
    print(f"输出 {out}/ metrics.md · diff.json · compare.html")
    return 0
