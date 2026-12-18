"""失败样本台账的执行体：读 ``out/failures.jsonl``，回答「错在哪、要不要改规则」。

台账由批次校验在失败时追加，一次失败运行一行。这里只读不写（导出目标文件除外），
也不参与任何门禁。单独成一个入口是因为失败样本的价值在于可统计：
哪个错误码最常犯、同一份内容被拒了几次、哪些批次反复不过——
这些数字决定下一步该补哪条规则，而不是靠回忆。
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path

from novel_atlas.core.book import book_of, emit_json
from novel_atlas.core.store import AtlasStore, manifest_path

LOG_NAME = "failures.jsonl"
DEFAULT_LIMIT = 20
PREVIEW = 5


def read_ledger(book: Path) -> tuple[list[dict], Path]:
    """读台账；坏行跳过，不让一行脏数据拖垮整份统计。"""
    path = Path(book) / "out" / LOG_NAME
    if not path.exists():
        return [], path
    entries = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            entries.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return entries, path


def flatten_errors(entries) -> list[dict]:
    """把「一次运行一行」摊平成「一条错误一行」，便于按错误码统计。"""
    rows = []
    for entry in entries:
        for item in entry.get("errors") or []:
            rows.append({
                "ts": entry.get("ts"),
                "batch": entry.get("batch"),
                "sha": entry.get("sha"),
                "attempt": entry.get("attempt"),
                "code": item.get("code") or "unknown",
                "chapter": item.get("chapter"),
                "message": item.get("message") or "",
            })
    return rows


def low_confidence(book: Path):
    """从档案找低置信与未标注的断言；没有档案或读不出来时返回 ``None``。

    只加载关系与伏笔两个域：低置信标注只在这两处。
    """
    if not manifest_path(book).is_file():
        return None
    try:
        data = AtlasStore(book, needs=("relations", "foreshadows")).data
    except SystemExit:               # 切片缺失或损坏：统计不了就不统计
        return None
    out = {"relations": {"low": [], "unmarked": 0},
           "foreshadows": {"low": [], "unmarked": 0}}
    for relation in data.get("relations") or []:
        confidence = relation.get("confidence")
        label = f"{relation.get('s')}→{relation.get('t')}"
        if confidence == "low":
            out["relations"]["low"].append(label)
        elif confidence is None:
            out["relations"]["unmarked"] += 1
    for foreshadow in data.get("foreshadows") or []:
        confidence = foreshadow.get("confidence")
        label = f"{foreshadow.get('id')}：{(foreshadow.get('content') or '')[:24]}"
        if confidence == "low":
            out["foreshadows"]["low"].append(label)
        elif confidence is None:
            out["foreshadows"]["unmarked"] += 1
    return out


def _run_stats(book: Path, as_json: bool) -> int:
    entries, _path = read_ledger(book)
    rows = flatten_errors(entries)
    if not entries:
        if as_json:
            print(json.dumps({
                "ok": True, "status": "ok", "command": "failures stats",
                "book": str(book), "runs": 0, "errors": 0,
                "note": "还没有失败记录：lint_batch 失败时会自动记入 out/failures.jsonl",
            }, ensure_ascii=False, indent=2))
        else:
            print("还没有失败记录。lint_batch 校验失败时会自动记入 "
                  f"out/{LOG_NAME}；这里统计的是历史失败分布。")
        return 0

    by_code = Counter(row["code"] for row in rows)
    # 同一条错误会被重复记（内容没改就重跑）：「问题数」按（批次, 码, 文案）去重，
    # 比记录数更能说明到底有几个坑要补。
    distinct = {(row["batch"], row["code"], row["message"]) for row in rows}
    distinct_by_code = Counter(code for _, code, _ in distinct)
    batches_by_code = defaultdict(set)
    for row in rows:
        batches_by_code[row["code"]].add(row["batch"])
    repeated = [entry for entry in entries if (entry.get("attempt") or 1) > 1]
    busiest = Counter(entry.get("batch") for entry in entries).most_common(PREVIEW)
    low = low_confidence(book)

    if as_json:
        emit_json("failures stats", book, 0,
                  runs=len(entries), errors=len(rows), distinct_errors=len(distinct),
                  batches=sorted({entry.get("batch") for entry in entries}),
                  by_code=[{"code": code, "count": count, "distinct": distinct_by_code[code],
                            "batches": len(batches_by_code[code])}
                           for code, count in by_code.most_common()],
                  repeated_same_content=len(repeated),
                  busiest_batches=[{"batch": name, "runs": count} for name, count in busiest],
                  low_confidence=low)
        return 0

    print(f"失败台账 out/{LOG_NAME}")
    print(f"  失败运行 {len(entries)} 次 · 错误记录 {len(rows)} 条 · "
          f"不同问题 {len(distinct)} 个 · 涉及批次 "
          f"{len({entry.get('batch') for entry in entries})} 个")
    if rows:
        print(f"  时间范围 {min(row['ts'] for row in rows if row['ts'])} → "
              f"{max(row['ts'] for row in rows if row['ts'])}")
    print("按错误码（记录 / 不同问题）：")
    for code, count in by_code.most_common():
        print(f"  {count:4d} 次 / {distinct_by_code[code]:3d} 个  {code:32s} "
              f"{len(batches_by_code[code])} 个批次")
    if repeated:
        names = "、".join(sorted({entry.get("batch") for entry in repeated}))
        print(f"同一份内容被重复拒绝 {len(repeated)} 次（{names}）："
              "内容没改就重跑，改 prompt 比改 JSON 更有效")
    print("最常失败的批次：")
    for name, count in busiest:
        print(f"  {name}: {count} 次")
    if low is None:
        print("低置信断言：还没有 atlas/（先跑 merge.py 生成档案），跳过")
        return 0
    relation_low, foreshadow_low = low["relations"]["low"], low["foreshadows"]["low"]
    print("低置信断言（建议人工复核）：")
    print(f"  关系 low {len(relation_low)} 条 · 未标注 {low['relations']['unmarked']} 条")
    for label in relation_low[:PREVIEW]:
        print(f"    - {label}")
    print(f"  伏笔 low {len(foreshadow_low)} 条 · 未标注 {low['foreshadows']['unmarked']} 条")
    for label in foreshadow_low[:PREVIEW]:
        print(f"    - {label}")
    if not relation_low and not foreshadow_low:
        print("  （没有 low；未标注按 medium 处理，不算错）")
    return 0


def _run_list(book: Path, args) -> int:
    entries, _path = read_ledger(book)
    rows = flatten_errors(entries)
    if args.code:
        rows = [row for row in rows if row["code"] == args.code]
    if args.batch:
        rows = [row for row in rows if row["batch"] == args.batch]
    limit = DEFAULT_LIMIT if args.limit is None else args.limit
    rows = rows[-limit:] if limit else rows
    if args.json:
        emit_json("failures list", book, 0, count=len(rows), items=rows)
        return 0
    if not rows:
        print("没有匹配的失败记录。")
        return 0
    for row in rows:
        chapter = f"·ch{row['chapter']}" if row["chapter"] else ""
        print(f"[{row['ts']}] {row['batch']}{chapter} #{row['attempt']} {row['code']}")
        print(f"    {row['message']}")
    return 0


def _run_export(book: Path, args) -> int:
    entries, _path = read_ledger(book)
    rows = flatten_errors(entries)
    target = Path(args.out) if args.out else Path(book) / "out" / "failures.md"
    if not rows:
        print("没有失败记录可导出。")
        return 0
    by_code = defaultdict(list)
    for row in rows:
        by_code[row["code"]].append(row)
    distinct = {(row["batch"], row["message"]) for row in rows}
    lines = ["# 失败样本清单", "",
             f"来源：`out/{LOG_NAME}`（{len(entries)} 次失败运行，{len(rows)} 条错误记录，"
             f"去重后 {len(distinct)} 个不同问题）", "",
             "用途：按错误码逐条回看原文，决定是补 prompt、补规则，还是把样本"
             "升级成测试用例。列出的都是**机器拒绝过**的样本，不是推测。", ""]
    for code, items in sorted(by_code.items(), key=lambda pair: -len(pair[1])):
        batches = sorted({item["batch"] for item in items})
        lines += [f"## `{code}`（{len(items)} 条 · {len(batches)} 个批次）", ""]
        seen = set()
        for item in items:
            key = (item["batch"], item["message"])
            if key in seen:
                continue
            seen.add(key)
            chapter = f" 第 {item['chapter']} 章" if item["chapter"] else ""
            lines.append(f"- `{item['batch']}`{chapter}（第 {item['attempt']} 次拒绝）："
                         f"{item['message']}")
        lines.append("")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("\n".join(lines), encoding="utf-8")
    print(f"已导出 {len(rows)} 条错误（去重后 {len(distinct)} 条） → {target}")
    return 0


def run_failures(args, script: str, parser=None) -> int:
    """失败台账入口的执行体。"""
    if not getattr(args, "book", None):
        message = "--book 需要书目录，例如 --book output/某书"
        if parser is not None:
            parser.error(message)
        raise SystemExit(message)
    if not getattr(args, "command", ""):
        message = "要指定子命令：stats / list / export"
        if parser is not None:
            parser.error(message)
        raise SystemExit(message)

    book = book_of(args.book)
    if args.command == "stats":
        return _run_stats(book, args.json)
    if args.command == "list":
        return _run_list(book, args)
    return _run_export(book, args)
