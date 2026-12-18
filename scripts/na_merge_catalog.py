"""从已写批次生成权威目录，供后续批次沿用标识。

长书分批抽取时，各批彼此不共享上下文：同名实体各起标识、地点换名另起标识、
伏笔漏填回收章，是最主要的误差来源。这里对已写出的批次做一次试合并，
把合并阶段真正会采用的规范标识与尚未回收的伏笔整理成可直接粘贴的紧凑块。

本模块只读 ``out/batch-*.json``、体系文件、待处理清单与人工合并结论，
不写档案，也不改任何批次。
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import re
from pathlib import Path

from novel_atlas.core.batches import load_batches
from novel_atlas.core.book import book_of, emit_json, read_json
from novel_atlas.merge.entities import merge_entities
from novel_atlas.merge.foreshadows import merge_foreshadows
from novel_atlas.merge.places import merge_places
from novel_atlas.merge.realms import PENDING_FILE, collect_pending

MAX_ENTITIES = 200
MAX_ALIASES = 3
MAX_FORESHADOWS = 120
MAX_PLACES = 200
MAX_CONTENT = 50

# 待处理清单里的结论在这里怎么称呼；没写结论的一律按待处理展示。
VERDICT_LABEL = {
    "pending": "待处理",
    "realm": "已确认是境界（跑 synthesize 后生效）",
    "alias": "已归入已有境界",
    "ignore": "已标为不是境界",
}


def batch_order(name: str) -> int:
    """批次名里的序号；没有数字的排在最前。"""
    match = re.search(r"(\d+)", Path(name).stem)
    return int(match.group(1)) if match else 0


def read_pairs(book: Path, before: str) -> list[tuple[str, dict]]:
    """读入批次；``--before`` 之前的才算。

    写第一批之前 ``out/`` 还是空的，此时目录要给「暂无」的空表，
    而不是让流程的第一条命令直接以非零码退出。
    """
    pairs = load_batches(book / "out", allow_empty=True)
    if before:
        ceiling = batch_order(before)
        pairs = [(name, batch) for name, batch in pairs if batch_order(name) < ceiling]
    return pairs


def _dry_run(pairs, overrides) -> tuple[list[dict], list[dict], list[dict], list[str]]:
    """试合并实体、伏笔、地点；归并过程的提示语收进列表，不直接打印。"""
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        entities, _id_map, _log = merge_entities(pairs, overrides)
        taken = {entity["id"] for entity in entities}
        foreshadows = merge_foreshadows(pairs, taken_ids=taken)
        places = merge_places(pairs, taken_ids=taken,
                              entity_names={entity.get("id"): entity.get("name")
                                            for entity in entities})
    notes = [line.strip() for line in buffer.getvalue().splitlines() if line.strip()]
    return entities, foreshadows, places, notes


def _realm_block(realms_spec: dict, lines: list[str]) -> list[dict]:
    """体系段：按族、层级、名字排好，未核实的加问号。"""
    realms = realms_spec.get("realms") or []
    lines.append("## 本书已确认的境界体系（权威；power_history 的 realm 用这里的 id，"
                 "体系里还没有的境界直接写原文里的境界名）")
    if realms:
        family_names = {item.get("id"): item.get("name")
                        for item in realms_spec.get("families") or []}
        ordered = sorted(realms, key=lambda item: (item.get("family") or "",
                                                   item.get("rank") or 0,
                                                   str(item.get("name"))))
        for realm in ordered:
            mark = "" if realm.get("verified") else "?"
            family = family_names.get(realm.get("family"), "—")
            lines.append(f"{realm.get('name')}{mark}｜{family}"
                         f" rank {realm.get('rank')}｜id {realm.get('id')}")
    else:
        lines.append("（未生成：没有识别出境界体系——可能是定义句的句式没命中，也可能这本书没有"
                     "修为设定；确认有的话先写 realms.overrides.json。"
                     "抽取时 realms 留空，不要自创等级）")
    lines.append("")
    return realms


def _pending_block(book: Path, pairs, realms: list[dict], realms_spec: dict,
                   lines: list[str]) -> dict:
    """抽取时发现、体系里还没有的境界名。只列出来，结论由合并阶段写回。"""
    found = collect_pending(pairs, realms, realms_spec.get("excluded") or [])
    if found:
        saved = read_json(book / PENDING_FILE, {}) or {}
        verdicts = {item.get("name"): item.get("status") or "pending"
                    for item in saved.get("items") or []}
        lines.append(f"## 抽取阶段发现、体系里还没有的境界名（{len(found)} 个；"
                     f"对照原文确认后把结论写进 {PENDING_FILE}）")
        for name in sorted(found):
            first = min(found[name],
                        key=lambda sample: (sample.get("ch") is None, sample.get("ch") or 0))
            where = f"ch{first['ch']}" if isinstance(first.get("ch"), int) else "章号未写"
            who = f" {first['entity']}" if first.get("entity") else ""
            verdict = verdicts.get(name)
            lines.append(f"{name}｜{where}{who}｜{VERDICT_LABEL.get(verdict, verdict)}")
        lines.append("")
    return found


def _entity_block(entities: list[dict], lines: list[str]) -> None:
    """实体段：正名在前、标识在后——抽取时认人靠名字，标识只是要抄对的键。"""
    lines.append("## 已登场实体目录（正名｜类型｜别名｜id）")
    for entity in entities[:MAX_ENTITIES]:
        aliases = "、".join(list(entity.get("aliases") or [])[:MAX_ALIASES]) or "-"
        lines.append(f"{entity.get('name')}｜{entity.get('type')}｜{aliases}｜{entity.get('id')}")
    if len(entities) > MAX_ENTITIES:
        lines.append(f"…其余 {len(entities) - MAX_ENTITIES} 条略；沿用已有 id，新实体可不写 id")
    if not entities:
        lines.append("（暂无已登场实体）")
    lines.append("")


def _place_block(places: list[dict], lines: list[str]) -> None:
    """地点段：标识必须沿用，换名另起会让父子关系整片悬空。"""
    lines.append("## 已登场地点目录（id｜名称｜层级）")
    for place in places[:MAX_PLACES]:
        level = place.get("level")
        lines.append(f"{place.get('id')}｜{place.get('name')}｜"
                     f"{f'L{level}' if isinstance(level, int) else 'L?'}")
    if len(places) > MAX_PLACES:
        lines.append(f"…其余 {len(places) - MAX_PLACES} 条略；地点 id 必须沿用，不要另起新 id")
    if not places:
        lines.append("（暂无已登场地点）")
    lines.append("")


def _foreshadow_block(foreshadows: list[dict], lines: list[str]) -> list[dict]:
    """未回收伏笔段：没有回收章、也没被丢弃的才算数。"""
    open_items = [item for item in foreshadows
                  if item.get("payoff_ch") is None and item.get("status") != "dropped"]
    lines.append("## 尚未回收的伏笔（id｜内容｜埋设章）")
    for item in open_items[:MAX_FORESHADOWS]:
        content = str(item.get("content") or "")[:MAX_CONTENT]
        lines.append(f"{item.get('id')}｜{content}｜ch{item.get('plant_ch')}")
    if len(open_items) > MAX_FORESHADOWS:
        lines.append(f"…其余 {len(open_items) - MAX_FORESHADOWS} 条略")
    if not open_items:
        lines.append("（暂无）")
    lines.append("")
    return open_items


def build(book: Path, before: str = "") -> tuple[str, dict, list[str]]:
    """生成目录正文、计数与提示语。"""
    pairs = read_pairs(book, before)
    overrides = read_json(book / "merge_overrides.json", {})
    realms_spec = read_json(book / "realms.json", {})
    entities, foreshadows, places, notes = _dry_run(pairs, overrides)

    lines: list[str] = []
    realms = _realm_block(realms_spec, lines)
    found = _pending_block(book, pairs, realms, realms_spec, lines)
    _entity_block(entities, lines)
    _place_block(places, lines)
    open_items = _foreshadow_block(foreshadows, lines)

    body = "\n".join(lines)
    digest = hashlib.sha256(body.encode("utf-8")).hexdigest()[:12]
    header = (f"catalog-hash: {digest} · 读入批次 {len(pairs)} · "
              f"实体 {len(entities)} · 地点 {len(places)} · 未回收伏笔 {len(open_items)}\n\n")
    counts = {
        "batches": len(pairs),
        "entities": len(entities),
        "places": len(places),
        "open_foreshadows": len(open_items),
        "realms": len(realms),
        "realm_pending": len(found),
        "hash": digest,
    }
    return header + body, counts, notes


def run_catalog(args, script: str) -> int:
    """目录入口的执行体。"""
    book = book_of(args.book)
    text, counts, notes = build(book, args.before or "")

    if args.out:
        # 相对路径按当前工作目录解析，与其它写文件入口的 --out 语义保持一致；
        # 不按书目录，避免同一套命令里两个 --out 含义不同。
        target = Path(args.out)
        target.write_text(text + "\n", encoding="utf-8", newline="\n")
        print(f"目录已写入 {target}")

    if args.json:
        emit_json("catalog", book, 0, before=args.before or None,
                  out=str(args.out) if args.out else None,
                  counts=counts, notes=notes, catalog=text)
        return 0

    if not args.out:
        print(text)
    return 0
