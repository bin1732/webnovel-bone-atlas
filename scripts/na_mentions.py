"""伏笔提及追踪：按关键词在全文中的出现轨迹，重算「沉默时长」。

只看「埋设章到当前章跨了多少章」会大量误报：一条主线伏笔第 7 章埋下、
第 196 章还在提，跨度 190 章却根本没被遗忘。真正该报警的是埋下后就不再提的那种，
所以判定看的是沉默时长：

    埋了多久 = 当前章 - 埋设章        （仅作展示）
    沉默多久 = 当前章 - 最后提及章    （超期只看这个）

关键词优先取伏笔描述里出现的实体名与地名，再按稀有度过滤：
出现在太多章里的名字（主角名）没有区分度，只在少数章出现的专名才是好指纹。
"""

from __future__ import annotations

import json
import sys
from bisect import bisect_right

from novel_atlas.core.book import book_of, chapter_files, emit_json
from novel_atlas.core.store import ALL_DOMAINS, AtlasStore, write_atlas
from novel_atlas.merge.foreshadows import apply_status

# 出现在超过这么多比例章节里的名字不能当指纹
MAX_DF_RATIO = 0.10
# 至少这么长才算有效关键词：单字名误报太多
MIN_KW_LEN = 2
DEFAULT_MIN_SILENT = 50
SILENT_ROWS = 12

MENTIONS_FILE = "mentions.json"
PLACE_CHECK_FILE = "place-first-check.json"


def build_corpus(chapters_dir, up_to=None) -> tuple[str, list[tuple[int, int, int]]]:
    """把章节拼成一个大字符串，同时记下每章在其中的区间。

    ``up_to`` 只收章号不超过它的章节：只分析了前 N 章时必须传 N，
    否则没分析的后文会被算进「最后提及」，沉默时长全部失真。
    """
    files = chapter_files(chapters_dir)
    if not files:
        raise SystemExit(f"{chapters_dir} 里没有 ch-*.txt，请先跑 chunk.py")

    parts: list[str] = []
    spans: list[tuple[int, int, int]] = []
    cursor = 0
    for number, path in files:
        if up_to is not None and number > up_to:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        spans.append((number, cursor, cursor + len(text)))
        parts.append(text)
        cursor += len(text) + 1          # +1 是拼接时补的换行
    return "\n".join(parts), spans


def chapters_of(corpus: str, spans, needle: str) -> list[int]:
    """``needle`` 出现过的章号，升序去重。"""
    if not needle:
        return []
    starts = [span[1] for span in spans]
    found: set[int] = set()
    position = corpus.find(needle)
    while position >= 0:
        index = bisect_right(starts, position) - 1
        if index >= 0:
            found.add(spans[index][0])
        position = corpus.find(needle, position + 1)
    return sorted(found)


def proper_names(data: dict) -> set[str]:
    """实体名与真实地名（含别名）。虚拟容器只是挂载用的伪地名，排除。"""
    names: set[str] = set()
    for entity in data.get("entities") or []:
        for name in [entity.get("name")] + list(entity.get("aliases") or []):
            if name and len(name) >= MIN_KW_LEN:
                names.add(name)
    for place in data.get("places") or []:
        if place.get("virtual"):
            continue
        for name in [place.get("name")] + list(place.get("aliases") or []):
            if name and len(name) >= MIN_KW_LEN:
                names.add(name)
    return names


def pick_keywords(content: str, names, df: dict, total_ch: int) -> list[str]:
    """从伏笔描述里挑出有区分度的关键词。

    排序键三层：稀有度优先，其次长度（长的更具体），最后名字兜底——
    名字来自集合，不兜底会随进程哈希变，同一份数据两次跑出不同关键词。
    """
    hits = [name for name in names if name in content]
    hits.sort(key=lambda name: (df.get(name, 0), -len(name), name))
    ceiling = max(2, int(total_ch * MAX_DF_RATIO))
    keep = [name for name in hits if df.get(name, 0) <= ceiling]
    return keep[:3] if keep else hits[:1]


def place_first_mismatch(data: dict, corpus: str, spans) -> list[dict]:
    """反查地点首现章，列出与 ``first_ch`` 不一致的候选。

    只做交叉校验，不改数据：别名与简称可能误命中，需人工确认后再回写。
    """
    rows = []
    for place in data.get("places") or []:
        if place.get("virtual"):
            continue
        needles = [place.get("name")] + list(place.get("aliases") or [])
        needles = [name for name in needles if name and len(name) >= MIN_KW_LEN]
        if not needles:
            continue
        hits = sorted(set().union(*(set(chapters_of(corpus, spans, name))
                                    for name in needles)))
        if not hits:
            continue
        declared = place.get("first_ch")
        first = hits[0]
        if isinstance(declared, int) and declared != first:
            rows.append({
                "id": place.get("id"), "name": place.get("name"),
                "first_ch": declared, "text_first_ch": first,
                "delta": first - declared, "keywords": needles,
                "mentions": hits[:20],
            })
    return rows


def _track(data: dict, corpus: str, spans, names, df: dict,
           total_ch: int, live: int) -> tuple[dict, list[dict]]:
    """逐条伏笔算关键词、提及章、最后提及章与沉默时长。"""
    tracked: dict = {}
    unmatched: list[dict] = []
    for item in data.get("foreshadows") or []:
        fid = item.get("id")
        content = item.get("content") or ""
        keywords = pick_keywords(content, names, df, total_ch)
        if not keywords:
            # 没匹配到专名时给可执行建议，别只报一个数字。
            candidates = [name for name in names
                          if name not in content and len(name) >= MIN_KW_LEN]
            candidates.sort(key=lambda name: (df.get(name, 0), -len(name), name))
            unmatched.append({"id": fid, "content": content[:48],
                              "suggest": candidates[:3]})
            continue
        chapters = sorted(set().union(*(set(chapters_of(corpus, spans, word))
                                        for word in keywords)))
        chapters = [number for number in chapters
                    if number >= (item.get("plant_ch") or 0)]      # 只看埋设之后
        last = chapters[-1] if chapters else None
        tracked[fid] = {
            "keywords": keywords,
            "mentions": chapters,
            "last_mention_ch": last,
            "silent": (live - last) if last else None,
        }
    return tracked, unmatched


def _print_silence(tracked: dict, data: dict, min_silent: int) -> None:
    """沉默时长统计表。带 id 与摘要前 12 字，两条共用关键词时也分得清。"""
    content_of = {item.get("id"): (item.get("content") or "")
                  for item in data.get("foreshadows") or []}
    rows = [(fid, value) for fid, value in tracked.items() if value["silent"] is not None]
    rows.sort(key=lambda pair: -pair[1]["silent"])
    print(f"\n=== 沉默最久的 {min(SILENT_ROWS, len(rows))} 条 ===")
    print(f"  {'沉默':>5}  {'最后提及':>8}  伏笔  摘要")
    for fid, value in rows[:SILENT_ROWS]:
        print(f"  {value['silent']:>5}  {value['last_mention_ch']:>8}  {fid}  "
              f"{content_of.get(fid, '')[:12]}  {'/'.join(value['keywords'])}")
    active = [value for _, value in rows if value["silent"] <= min_silent]
    print(f"\n线索仍活跃（沉默 ≤{min_silent} 章）：{len(active)} 条")
    print(f"线索已断（沉默 >{min_silent} 章）：{len(rows) - len(active)} 条")


def run_mentions(args, script: str, parser=None) -> int:
    """提及追踪入口的执行体。"""
    if not getattr(args, "book", None):
        message = "--book 需要书目录，例如 --book output/某书"
        if parser is not None:
            parser.error(message)
        raise SystemExit(message)

    mode = args.command or "scan"
    min_silent = DEFAULT_MIN_SILENT if getattr(args, "min_silent", None) is None \
        else args.min_silent
    want_report = mode == "report"
    want_apply = mode == "apply"
    want_places = mode == "places"

    # --json 时人读输出改走 stderr，stdout 只留最后那一个 JSON。
    saved_stdout = sys.stdout
    if args.json:
        sys.stdout = sys.stderr

    root = book_of(args.book)
    data = AtlasStore(root, needs=ALL_DOMAINS).data

    # 沉默时长只能在「已分析到的章」里算：原文有 2443 章、只拆了前 500 章时，
    # 用全书做分母会让每条伏笔都显示沉默上千章，并把错误的状态写回去。
    analyzed = max((item.get("ch") or 0 for item in data.get("chapters") or []),
                   default=0) or None
    corpus, spans = build_corpus(root / "chapters", up_to=analyzed)
    total_ch = len(spans)
    live = max(number for number, _, _ in spans)

    on_disk = len(list((root / "chapters").glob("ch-*.txt")))
    if analyzed and on_disk > total_ch:
        print(f"注意：原文 {on_disk} 章，只算已分析的 {total_ch} 章（第 {live} 章为止）")

    if want_places:
        rows = place_first_mismatch(data, corpus, spans)
        target = root / PLACE_CHECK_FILE
        target.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"地点首现交叉校验：{len(rows)} 条与 first_ch 不一致 → {target}")
        for row in rows[:12]:
            print(f"  {row['id']:<28} 标注 {row['first_ch']:>4} · "
                  f"原文 {row['text_first_ch']:>4}  {row['name']}")

    names = proper_names(data)
    df = {name: len(chapters_of(corpus, spans, name)) for name in names}
    tracked, unmatched = _track(data, corpus, spans, names, df, total_ch, live)

    target = root / MENTIONS_FILE
    target.write_text(json.dumps(tracked, ensure_ascii=False, indent=1), encoding="utf-8")

    total_foreshadows = len(data.get("foreshadows") or [])
    print(f"章节 {total_ch} · 已分析到第 {live} 章")
    print(f"伏笔 {total_foreshadows} 条，追踪成功 {len(tracked)} 条"
          f"（{'%d 条无可用关键词' % len(unmatched) if unmatched else '全部命中'}）")
    for row in unmatched:
        hint = (f"这条描述里没有实体名；本书稀有专名例如 {', '.join(row['suggest'])}，"
                f"确认对得上再写进 content" if row["suggest"]
                else "无稀有专名，改为从原文补关键词")
        print(f"  未匹配 {row['id']}：{row['content']} → {hint}")
    print(f"输出 {target}")

    threshold_used = changes = None
    if want_apply:
        # 直接写回档案，省掉「合并要跑两次」的别扭；状态重算复用合并阶段的规则，
        # 保证判定只有一处真源。
        for item in data.get("foreshadows") or []:
            record = tracked.get(item.get("id"))
            if record:
                item["last_mention_ch"] = record.get("last_mention_ch")
                item["keywords"] = record.get("keywords") or []
        threshold_used, changes = apply_status(data)
        written = write_atlas(root, data)
        print(f"已写回 {written}：阈值 {threshold_used} 章，{changes} 条状态被修正")

    if want_report:
        _print_silence(tracked, data, min_silent)

    if args.json:
        sys.stdout = saved_stdout
        most_silent = sorted([(fid, value) for fid, value in tracked.items()
                              if value["silent"] is not None],
                             key=lambda pair: -pair[1]["silent"])[:SILENT_ROWS]
        emit_json(f"mentions {mode}", root, 0,
                  chapters={"total": total_ch, "analyzed_to": live, "on_disk": on_disk},
                  foreshadows={"total": total_foreshadows, "tracked": len(tracked),
                               "no_keyword": unmatched},
                  mentions_file=str(target),
                  applied=bool(want_apply), threshold=threshold_used,
                  applied_changes=changes,
                  most_silent=[{"id": fid, **value} for fid, value in most_silent])
    return 0
