"""境界扫描：枚举句、上下位句与数词族给出关系边，再聚成可比域。

三步：

1. 词从语料来——只认元词汇与单位量词，不认具体境界名；
2. 顺序从关系来——枚举、上下位、数词族给边；给不出先后就并列，不编；
3. 产物分层——机器只写扫描层，人工结论在人工层，权威文件由两者合成。
"""

from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path

from novel_atlas.core.book import read_chapters
from novel_atlas.core.textnum import (
    LEVEL_META,
    clean_candidate,
    cn2int,
    coord,
    int2cn,
    iter_sentences,
    split_items,
)
from novel_atlas.realms.frames import (
    FRAMES,
    NUM,
    NUM_UNIT_RE,
    REALM_CONTEXT_RE,
    STAGE_ANY_RE,
    STAGE_TAIL_RE,
    TECH_ADJ_RE,
    UNIT,
    UNIT_CHARS,
    enum_items,
    family_subject,
    looks_like_technique,
)

DEFAULT_FAMILY = "默认"
MIN_CANDIDATE_HITS = 3
MAX_DEFINITION_QUOTE = 160
MAX_SAMPLE_CHARS = 120
MAX_EDGE_EXPORT = 400
MAX_CARDINAL_SPAN = 20
MIN_STAGE_ITEMS = 2
MAX_STAGE_ITEMS = 8


def load_chapters(root):
    """按章号升序的 ``(章号, 原文)``。"""
    directory = Path(root) / "chapters"
    if not directory.is_dir():
        raise SystemExit(f"找不到 {directory}，请先运行 chunk.py")
    return read_chapters(directory)


def new_stat(name):
    return {"name": name, "count": 0, "r": 0, "o": 0,
            "chapters": set(), "frames": set(), "first_ch": None,
            "first_coord": None, "samples": [], "cardinal": None, "path": None,
            "unit_hits": 0, "mentions": 0, "mention_chs": set()}


def bump(stats, name, chapter, frame, sentence, coordinate):
    """记一次候选命中。"""
    if not name:
        return
    entry = stats.get(name)
    if entry is None:
        entry = stats[name] = new_stat(name)
    entry["count"] += 1
    entry["chapters"].add(chapter)
    if frame:
        entry["frames"].add(frame)
    if REALM_CONTEXT_RE.search(sentence):
        entry["r"] += 1
    else:
        entry["o"] += 1
    if entry["first_ch"] is None:
        entry["first_ch"] = chapter
        entry["first_coord"] = coordinate
    if len(entry["samples"]) < 3 and sentence not in entry["samples"]:
        entry["samples"].append(sentence.strip()[:MAX_SAMPLE_CHARS])


def add_edge(edges, low, high, weight, sentence, coordinate, kind):
    """加一条「低 → 高」的边。同一条边多次命中取最高权重。"""
    if not low or not high or low == high:
        return
    previous = edges.get((low, high))
    hit = {"weight": weight, "quote": (sentence or "").strip()[:MAX_SAMPLE_CHARS],
           "coordinate": coordinate or "", "kind": kind}
    if previous is None or previous["weight"] < weight:
        edges[(low, high)] = hit


def harvest_a(chapters):
    """阶段 A：只扫含境界语境的句子，产出候选、边、定义句、小境界句。

    定义句必须与元词汇同句。「灵根分为金木水火土」这类不含元词汇的句子不进：
    它是属性分类，不是等级链。
    """
    stats, edges, definitions, stages = {}, {}, [], []
    for chapter, text in chapters:
        for offset, sentence in iter_sentences(text):
            if not REALM_CONTEXT_RE.search(sentence):
                # 小境界句常常不带元词汇（「三转期分为初期、中期、后期」）。
                # 只放行「等级单位 + 分为」这类分句；它们解析出来后还要撞上已知
                # 境界名才被采用，所以放宽这一步不会带回属性分类那类噪声。
                if not (FRAMES["stage_named"].search(sentence)
                        or FRAMES["stage"].search(sentence)):
                    continue
            coordinate = coord(text, offset, chapter)

            # 小境界句先认出来：它列的是「某一级内部的层级」，不是整条链。
            # 让同一句再走定义句分支，就会把「初阶、中阶」当成两个大境界。
            stage_match = (FRAMES["stage"].search(sentence)
                           or FRAMES["stage_named"].search(sentence))
            if re.search(LEVEL_META, sentence) and stage_match is None:
                items = enum_items(sentence)
                if len(items) >= 2:
                    count_match = FRAMES["count"].search(sentence)
                    declared = cn2int(count_match.group(1)) if count_match else None
                    if declared is None:
                        # 「共九阶」「一共九转」——数量声明常这么写，不带元词汇
                        quantity = re.search(
                            rf"(?:共|共有|一共|合计|总共)\s*({NUM})\s*(?:{UNIT})", sentence)
                        if quantity:
                            declared = cn2int(quantity.group(1))
                    enum_match = FRAMES["enum"].search(sentence)
                    head = (enum_match.start() if enum_match
                            else re.search(LEVEL_META, sentence).start())
                    subject = family_subject(sentence, head)
                    definitions.append({
                        "names": items, "count": declared, "family_name": subject,
                        "ch": chapter, "coordinate": coordinate,
                        "quote": sentence.strip()[:MAX_DEFINITION_QUOTE],
                        "technique": looks_like_technique(items, subject),
                    })
                    for item in items:
                        bump(stats, item, chapter, "enum", sentence, coordinate)
                    for low, high in zip(items, items[1:]):
                        add_edge(edges, low, high, 3, sentence, coordinate, "enum")

            stage_hit = FRAMES["stage"].search(sentence)
            if stage_hit is None and STAGE_TAIL_RE.search(sentence) \
                    and re.search(LEVEL_META, sentence):
                stage_hit = STAGE_ANY_RE.search(sentence)
            raw_list = target = None
            if stage_hit is not None:
                raw_list = stage_hit.group(1)
            else:
                named = FRAMES["stage_named"].search(sentence)
                if named:
                    target, raw_list = named.group(1), named.group(2)
            if raw_list:
                # 先去掉「三个小境界」这类尾巴，否则最后一项会变成「后期三个小境界」
                raw = re.sub(rf"[一二三四五六七八九十百零〇\d]+(?:个|种)?(?:小)?"
                             r"(?:境界|阶段|层次|等级)$", "", raw_list)
                candidates = [item for item in map(clean_candidate, split_items(raw)) if item]
                candidates = [item for item in candidates if not re.match(rf"^{NUM}", item)]
                if MIN_STAGE_ITEMS <= len(candidates) <= MAX_STAGE_ITEMS:
                    # 「每一转大境界中又分初阶…」是全称断言：这一族的每一级都长这样。
                    # 记下来才能挂给整族，而不是只挂给句子里碰巧提到的那一级。
                    universal_match = re.search(rf"每一?\s*({UNIT})", sentence) or re.search(
                        r"每一(?:个|种|重)|每(?:个|种)(?:境界|层次)", sentence)
                    stages.append({
                        "items": candidates, "ch": chapter, "coordinate": coordinate,
                        "quote": sentence.strip()[:MAX_DEFINITION_QUOTE],
                        "sentence": sentence, "target": target,
                        "universal": bool(universal_match),
                        "unit": (universal_match.group(1)
                                 if universal_match and universal_match.groups() else None),
                    })

            for key in ("above", "below", "fromto"):
                for match in FRAMES[key].finditer(sentence):
                    low = clean_candidate(match.group(1))
                    high = clean_candidate(match.group(2))
                    if key == "below":
                        low, high = high, low
                    if low and high:
                        bump(stats, low, chapter, key, sentence, coordinate)
                        bump(stats, high, chapter, key, sentence, coordinate)
                        add_edge(edges, low, high, 1, sentence, coordinate, key)
            for key in ("break", "reach"):
                for match in FRAMES[key].finditer(sentence):
                    item = clean_candidate(match.group(1))
                    if item and not NUM_UNIT_RE.match(item):
                        bump(stats, item, chapter, key, sentence, coordinate)
    return stats, edges, definitions, stages


def harvest_b(chapters, stats):
    """阶段 B：全句跑形态框架。数词族是这一阶段唯一的新名字来源。

    「任意汉字 + 单位」的形态只用于核对已知名字，不召回新名字：中文没有词边界，
    6 字窗口会把「修为已至甲阶」切成「修为已至甲」。数词族以数字开头、边界清楚，
    所以放开；其余名字靠定义句与关系边。
    """
    cardinals = defaultdict(dict)      # 单位 → {数值: 名字}
    for chapter, text in chapters:
        for offset, sentence in iter_sentences(text):
            coordinate = coord(text, offset, chapter)
            for match in FRAMES["cardinal"].finditer(sentence):
                value = cn2int(match.group(1))
                unit = match.group(2)
                if not value:
                    continue
                # 名字取原文写法，不按数值重建：重建出的写法在正文里永远搜不到
                name = re.sub(r"^\s*第\s*", "", match.group(0)).replace(" ", "")
                entry = stats.get(name) or stats.setdefault(name, new_stat(name))
                entry["cardinal"] = (unit, value)
                cardinals[unit].setdefault(value, name)
                if entry["first_ch"] is None:
                    entry["first_ch"] = chapter
                    entry["first_coord"] = coordinate
                if len(entry["samples"]) < 3 and sentence not in entry["samples"]:
                    entry["samples"].append(sentence.strip()[:MAX_SAMPLE_CHARS])
                left = sentence[max(0, match.start() - 8):match.start()]
                if TECH_ADJ_RE.search(left):
                    entry["frames"].add("technique")
            for match in FRAMES["prefix_seq"].finditer(sentence):
                value = cn2int(match.group(2))
                if value is None:
                    continue
                name = f"{match.group(1)}{value}"
                entry = stats.get(name) or stats.setdefault(name, new_stat(name))
                entry["cardinal"] = ("序列", value)
                if entry["first_ch"] is None:
                    entry["first_ch"] = chapter
                    entry["first_coord"] = coordinate
                if len(entry["samples"]) < 3 and sentence not in entry["samples"]:
                    entry["samples"].append(sentence.strip()[:MAX_SAMPLE_CHARS])

    # 全书提及统计：定义句只给「谁在链里」，反复出现与「名字 + 单位」
    # 才是「它确实是这本书的境界」的证据。专名几乎从不接等级单位。
    names = sorted(stats, key=len, reverse=True)
    if names:
        pattern = re.compile("|".join(map(re.escape, names)))
        for chapter, text in chapters:
            for match in pattern.finditer(text):
                entry = stats.get(match.group(0))
                if entry is None:
                    continue
                entry["mentions"] += 1
                entry["mention_chs"].add(chapter)
                following = text[match.end():match.end() + 1]
                if following and following in UNIT_CHARS:
                    entry["unit_hits"] += 1
    return cardinals


def cardinal_edges(cardinals, edges, quote_of):
    """数词族按数值加边：相邻数值成边，避免全部连成网格。

    序列族是反序（数字越大越弱），所以边要反过来。
    """
    for unit, by_value in cardinals.items():
        values = sorted(by_value)
        sequence = list(reversed(values)) if unit == "序列" else values
        for low, high in zip(sequence, sequence[1:]):
            add_edge(edges, by_value[low], by_value[high], 3,
                     quote_of.get(by_value[low], ""), "", "cardinal")


def expand_cardinal_range(cardinals, stats, definitions):
    """定义句声明了总数时，按数词族补齐 1..N。

    「分别是一转、二转、三转直至九转，共九转」只逐字写了头几项，中间几级靠
    这句话本身就能推出来。不补的话，连续性裁剪会把九转当缺口后的一员丢掉。

    只对声明了总数、且有 ≥2 个成员出现在同一单位数词族里的定义句生效，上限 20：
    再大就不是等级序列了。
    """
    added = []
    for unit, by_value in cardinals.items():
        marks = [item for item in definitions
                 if isinstance(item.get("count"), int)
                 and 2 <= item["count"] <= MAX_CARDINAL_SPAN
                 and sum(1 for name in item["names"]
                         if ((stats.get(name) or {}).get("cardinal") or ("",))[0] == unit) >= 2]
        if not marks:
            continue
        span = max(item["count"] for item in marks)
        for value in range(1, span + 1):
            if value in by_value:
                continue
            name = f"{int2cn(value)}{unit}"
            entry = stats.get(name) or stats.setdefault(name, new_stat(name))
            entry["cardinal"] = (unit, value)
            entry["frames"].add("cardinal")
            if entry["first_ch"] is None:
                entry["first_ch"] = marks[0].get("ch")
                entry["first_coord"] = marks[0].get("coordinate")
                entry["samples"].append((marks[0].get("quote") or "")[:MAX_SAMPLE_CHARS])
            by_value[value] = name
            added.append(name)
    return added


def trim_cardinals(cardinals, stats, defs_by_name):
    """把数词族裁成「一条真实的等级序列」。

    两条都不满足就不算等级体系：

    - **从 1 起连续**：中间缺一个就说明它不是同一序列，缺口之后的值全丢；
    - **有支撑**：只出现一次、后面也不接等级单位的同形词，是修辞不是境界。

    不做「保留最大值」：宁可少一级交人补，也不让一句成语把九级的链条拉成一百级。
    """
    dropped = []
    for unit, by_value in list(cardinals.items()):
        values = sorted(by_value)
        run, expect = [], 1
        for value in values:
            if value == expect:
                run.append(value)
                expect += 1
            elif value > expect:
                break
        keep = set(run)
        for value in list(by_value):
            name = by_value[value]
            if value not in keep:
                by_value.pop(value)
                stats.pop(name, None)
                dropped.append(name)
                continue
            entry = stats.get(name) or {}
            if (name not in defs_by_name and entry.get("unit_hits", 0) == 0
                    and entry.get("mentions", 0) < 2):
                by_value.pop(value)
                stats.pop(name, None)
                dropped.append(name)
        if len(by_value) < 2:
            for name in by_value.values():
                stats.pop(name, None)
                dropped.append(name)
            cardinals.pop(unit, None)
    return dropped


def components(nodes, edges):
    """无向连通分量。"""
    adjacency = defaultdict(set)
    for low, high in edges:
        if low in nodes and high in nodes:
            adjacency[low].add(high)
            adjacency[high].add(low)
    seen, groups = set(), []
    for node in sorted(nodes):
        if node in seen:
            continue
        stack, group = [node], []
        seen.add(node)
        while stack:
            current = stack.pop()
            group.append(current)
            for neighbour in adjacency[current]:
                if neighbour not in seen:
                    seen.add(neighbour)
                    stack.append(neighbour)
        groups.append(group)
    return groups


def rank_levels(nodes, edges):
    """有向图分层：最长路径定层，同层并列。返回 ``(层级, 成环节点)``。

    与拓扑排序的区别：不强行排出全序。证据只够说明「A 低于 B」时其余节点并列。
    """
    nodes = set(nodes)
    predecessors = defaultdict(set)
    for low, high in edges:
        if low in nodes and high in nodes and low != high:
            predecessors[high].add(low)
    level = {node: 1 for node in nodes}
    for _ in range(len(nodes) + 1):
        changed = False
        for node in nodes:
            value = (1 if not predecessors[node]
                     else max(level[parent] for parent in predecessors[node]) + 1)
            if value != level[node]:
                level[node] = value
                changed = True
        if not changed:
            return level, set()
    # 没收敛说明有环：环内节点标出来交人，不删边、不丢条目
    cyclic = set()
    for node in nodes:
        value = (1 if not predecessors[node]
                 else max(level[parent] for parent in predecessors[node]) + 1)
        if value != level[node]:
            cyclic.add(node)
    return level, cyclic


def confidence_for(stat, degree, defs_by_name):
    """来源等级映射，不是加权分数：只用于排序注意力，不作准入门槛。"""
    if "migrated" in stat["frames"]:
        return 1.0
    name = stat["name"]
    if name in defs_by_name:
        return 0.9
    if stat["cardinal"]:
        return 0.9
    if degree.get(name, 0) >= 2:
        return 0.7
    total = stat["r"] + stat["o"]
    ratio = stat["r"] / total if total else 0
    return 0.5 if ratio >= 0.5 else 0.3


def origin_for(stat, defs_by_name):
    if stat["name"] in defs_by_name or "enum" in stat["frames"]:
        return "enum"
    if stat["cardinal"]:
        return "cardinal"
    return "suffix"


def next_default_name(families):
    """取不到主语的可比域叫「默认」；已有同名族时依次叫「默认2」「默认3」。"""
    taken = {family["name"] for family in families}
    if DEFAULT_FAMILY not in taken:
        return DEFAULT_FAMILY
    index = 2
    while f"{DEFAULT_FAMILY}{index}" in taken:
        index += 1
    return f"{DEFAULT_FAMILY}{index}"


def build_families(stats, edges, definitions, cardinals):
    """把候选聚类成可比域，并给出每族的类别。"""
    groups = components(set(stats), edges)
    defs_by_name = {}
    for item in definitions:
        for name in item["names"]:
            defs_by_name.setdefault(name, item)
    degree = defaultdict(int)
    for low, high in edges:
        degree[low] += 1
        degree[high] += 1

    families, fam_of = [], {}
    for group in groups:
        best, best_hit = None, 0
        for item in definitions:
            hit = len(set(item["names"]) & set(group))
            if hit > best_hit:
                best, best_hit = item, hit
        first_ch = min((stats[name]["first_ch"] for name in group
                        if stats[name]["first_ch"]), default=None)
        if best and best_hit >= 2:
            name = best.get("family_name") or ""
            kind = "technique_tier" if best.get("technique") else "realm"
            evidence = {"coordinate": best["coordinate"], "quote": best["quote"]}
            first_ch = first_ch or best["ch"]
        else:
            units = {stats[name]["cardinal"][0] for name in group
                     if stats[name].get("cardinal")}
            if len(units) == 1 and len(group) >= 2:
                name, kind = f"{next(iter(units))}体系", "realm"
            else:
                name, kind = "", "realm"
            evidence = None
        if not name:
            name = (next_default_name(families) if best and best_hit >= 2
                    else f"体系{len(families) + 1}")
        merged = next((family for family in families if family["name"] == name), None)
        if merged:
            merged["_nodes"].update(group)
            merged["first_ch"] = min([value for value in (merged["first_ch"], first_ch) if value],
                                     default=None)
            if not merged["evidence"] and evidence:
                merged["evidence"] = evidence
            for name in group:
                fam_of[name] = merged["id"]
        else:
            family_id = f"fam_{len(families) + 1:02d}"
            families.append({"id": family_id, "name": name, "power_kind": kind,
                             "first_ch": first_ch, "desc": "", "verified": False,
                             "evidence": evidence, "_nodes": set(group)})
            for name in group:
                fam_of[name] = family_id
    for family in families:
        family.pop("_nodes", None)
    return families, fam_of, defs_by_name, degree


def attach_stages(stages, realms, fam_of=None):
    """把小境界句挂到具体境界。

    两种挂法，都落到境界自身的 ``stages`` 上（族不存小境界）：

    - 句中点了名（「元婴期又分初期、中期、后期」）→ 只挂给那一级；
    - 全称句（「每一转大境界中又分初阶、中阶、高阶、巅峰」）→ 挂给该族每一级。
      这是原文对整族的断言，不是替作者补默认值。
    """
    by_name = {realm["name"]: realm for realm in realms}
    by_family = defaultdict(list)
    for realm in realms:
        by_family[(fam_of or {}).get(realm["name"]) or realm["family_name"]].append(realm)

    for stage in stages:
        sentence = stage.get("sentence") or ""
        universal = stage.get("universal")
        target = stage.get("target")
        if target:
            # 点名句：「筑基期分为初期、中期、后期」——「筑基期」以「筑基」开头
            candidates = sorted([name for name in by_name if target.startswith(name)],
                                key=len, reverse=True)
            if candidates and not by_name[candidates[0]]["stages"]:
                by_name[candidates[0]]["stages"] = list(stage["items"])
            continue
        # 「每一转」这个短语里含有「一转」，直接当点名句会把它挂给最低一级
        masked = (re.sub(rf"每(?:一|个|种)?\s*(?:{UNIT})?", "每□", sentence)
                  if universal else sentence)
        targets = sorted([name for name in by_name if name in masked], key=len, reverse=True)
        if targets:
            realm = by_name[targets[0]]
            if not realm["stages"]:
                realm["stages"] = list(stage["items"])
            continue
        if not universal:
            continue
        unit = stage.get("unit")
        pool = [realm for realm in realms if unit and realm["name"].endswith(unit)] or realms
        # 全称句至少要覆盖两级才算「整族」；只剩一级说明句子说的是别的东西
        covered = {key for key, members in by_family.items()
                   if len([realm for realm in members if realm in pool]) >= 2}
        for key in covered:
            for realm in by_family[key]:
                if realm in pool and not realm["stages"]:
                    realm["stages"] = list(stage["items"])


def filter_defs(definitions, stats):
    """只留可信的定义句。

    识别条件：列表里至少 3 个条目在全书反复出现或后面接等级单位。一本书里带顿号、
    带量词、又恰好提到元词汇的句子很多，它们的列表是人物或随机短语，不是等级链。
    整条不可信就整条丢，不做逐项修补。
    """
    kept = []
    for item in definitions:
        names = item["names"]
        if len(names) >= 3 and all(re.match(r"^序列\d+$", name) for name in names):
            kept.append(item)
            continue
        if item.get("count") and item["count"] == len(names):
            kept.append(item)
            continue
        # 总数对得上、条目本身又像等级名，就算可信定义句
        if (isinstance(item.get("count"), int) and len(names) >= 2
                and item["count"] > len(names)
                and sum(1 for name in names if name[-1:] in UNIT_CHARS) >= len(names) - 1):
            kept.append(item)
            continue
        # 条目本身是「数词 + 等级单位」：形态已经说明它是等级名
        if len(names) >= 2 and all(name[-1:] in UNIT_CHARS for name in names):
            kept.append(item)
            continue
        supported = 0
        for name in names:
            entry = stats.get(name) or {}
            if entry.get("unit_hits", 0) > 0 or entry.get("mentions", 0) >= 3:
                supported += 1
        if supported >= 3:
            kept.append(item)
    return kept


def build_scan(chapters):
    """两阶段召回 → 分族 → 定序 → 组装扫描层。"""
    stats, edges, definitions, stages = harvest_a(chapters)
    cardinals = harvest_b(chapters, stats)
    definitions = filter_defs(definitions, stats)

    defs_by_name = {}
    for item in definitions:
        for name in item["names"]:
            defs_by_name.setdefault(name, item)

    # 数词族只在「定义句已覆盖 ≥2 个条目」时才采纳，否则会凭空造出几十个体系
    adopted = {unit for unit, by_value in cardinals.items()
               if unit == "序列" or sum(1 for name in by_value.values()
                                        if name in defs_by_name) >= 2}
    for unit in list(cardinals):
        if unit in adopted:
            continue
        for name in cardinals[unit].values():
            stats.pop(name, None)
        cardinals.pop(unit)

    expand_cardinal_range(cardinals, stats, definitions)
    trim_cardinals(cardinals, stats, defs_by_name)

    quote_of = {name: (entry["samples"][0] if entry["samples"] else "")
                for name, entry in stats.items()}
    cardinal_edges(cardinals, edges, quote_of)

    families, fam_of, defs_by_name, degree = build_families(stats, edges, definitions, cardinals)

    # 单点候选（无边、无定义句、非数词族、族内仅它自己）不构成体系
    kept, dropped = {}, {}
    for name, entry in stats.items():
        # 留下需要硬证据：接等级单位、是数词族、或出自可信定义句
        strong = (entry["unit_hits"] > 0 or bool(entry["cardinal"])
                  or name in defs_by_name)
        if strong:
            kept[name] = entry
        else:
            dropped[name] = entry

    # 单级族不成立：境界体系至少两级
    stage_vocab = {item for stage in stages for item in stage["items"]}
    for name in list(kept):
        # 小境界不是另一套境界；已由定义句或数词族确认过的名字不动
        if name in stage_vocab and not kept[name].get("cardinal") \
                and name not in defs_by_name:
            dropped[name] = kept.pop(name)
    family_sizes = defaultdict(int)
    for name in kept:
        family_sizes[fam_of[name]] += 1
    for name in list(kept):
        if family_sizes[fam_of[name]] < 2:
            dropped[name] = kept.pop(name)

    # 功法层级：同句出现功法名 + 数字单位的，不当修为
    for name in list(kept):
        if "technique" in kept[name]["frames"]:
            dropped[name] = kept.pop(name)

    # 空族不写：某个分量全被筛掉时，它的族也不该留在结果里
    used = {fam_of[name] for name in kept}
    remap = {family["id"]: f"fam_{index:02d}" for index, family in enumerate(
        [family for family in families if family["id"] in used], 1)}
    families = [family for family in families if family["id"] in used]
    for family in families:
        family["id"] = remap[family["id"]]
    for name in kept:
        fam_of[name] = remap[fam_of[name]]

    # 定序：族内分层；数词族用数值当层级（序列反序）
    by_family = defaultdict(list)
    for name in kept:
        by_family[fam_of[name]].append(name)
    rank_of, cyclic_all = {}, set()
    for nodes in by_family.values():
        level, cyclic = rank_levels(nodes, edges)
        cyclic_all |= cyclic
        card_units = {stats[name]["cardinal"][0] for name in nodes
                      if stats[name].get("cardinal")}
        uniform = len(card_units) == 1 and all(stats[name].get("cardinal") for name in nodes)
        for name in nodes:
            card = stats[name]["cardinal"]
            if card and uniform and card[0] == "序列":
                values = [stats[item]["cardinal"][1] for item in nodes]
                rank_of[name] = max(values) + 1 - card[1]
            elif card and uniform:
                rank_of[name] = card[1]
            else:
                rank_of[name] = level[name]

    # 冲突：边方向与层级矛盾（只记录，不决议）
    conflicts = defaultdict(list)
    for (low, high), edge in edges.items():
        if low in rank_of and high in rank_of and rank_of[low] >= rank_of[high]:
            conflicts[high].append({"with": low, "quote_a": edge["quote"],
                                    "quote_b": "", "note": "边方向与层次矛盾"})

    realms = []
    for name, entry in kept.items():
        family = next(item for item in families if item["id"] == fam_of[name])
        realms.append({
            "family_name": family["name"],
            "power_kind": family["power_kind"],
            "name": name,
            "rank": rank_of[name],
            "path": entry.get("path"),
            "stages": [],
            "first_ch": entry["first_ch"],
            "desc": "",
            "aliases": [],
            "origin": origin_for(entry, defs_by_name),
            "confidence": confidence_for(entry, degree, defs_by_name),
            "verified": False,
            "conflicts": conflicts.get(name, []),
            "evidence": {"coordinate": entry["first_coord"] or "",
                         "quote": quote_of.get(name, "")},
        })
    realms.sort(key=lambda realm: (realm["family_name"], realm["rank"], realm["name"]))
    attach_stages(stages, realms, fam_of)

    # 排除清单只收「形态上像等级、判完不是」的候选
    stage_items = stage_vocab
    realm_names = sorted(kept, key=len, reverse=True)

    def audit_worthy(name, entry):
        if name in stage_items or not name:
            return False
        for known in realm_names:
            if known != name and name.startswith(known) \
                    and name[len(known):] in stage_items:
                return False            # 「三转初阶」= 境界 + 小境
        if any(name.endswith(known) and name != known for known in realm_names):
            return False                # 「蛊师三转」= 主语 + 境界
        # 只收「长得像境界」的：以等级单位收尾，或本来就被可信定义句点过名
        return name[-1] in UNIT_CHARS or name in defs_by_name

    excluded = [{"name": name, "kind": "noise",
                 "reason": "形态像等级，但无定义句、无关系边、非数词族",
                 "origin": origin_for(entry, defs_by_name),
                 "evidence": {"coordinate": entry["first_coord"] or "",
                              "quote": quote_of.get(name, "")}}
                for name, entry in dropped.items() if audit_worthy(name, entry)]

    warnings = []
    if cyclic_all:
        warnings.append(f"{len(cyclic_all)} 个候选处在关系环上，层次待人工确认"
                        f"（{'、'.join(sorted(cyclic_all)[:6])} 等）")
    if excluded:
        warnings.append(f"{len(excluded)} 个形态可疑的候选已列入 excluded")
    if not realms:
        warnings.append("未识别出任何境界体系：可能是定义句的句式没命中，也可能这本书没有修为设定；"
                        "确认有的话写 realms.overrides.json，再跑 synthesize")

    return {
        "schema": "realms-scan/1",
        "note": "机器扫描结果，可整份重写；人工结论请写 realms.overrides.json",
        "chapters": len(chapters),
        "families": families,
        "realms": realms,
        "excluded": excluded,
        "definitions": definitions,
        "stages": [{"items": stage["items"], "coordinate": stage["coordinate"],
                    "quote": stage["quote"]} for stage in stages],
        "edges": [{"from": low, "to": high, "weight": edge["weight"], "kind": edge["kind"],
                   "coordinate": edge["coordinate"], "quote": edge["quote"]}
                  for (low, high), edge in sorted(edges.items(),
                                                  key=lambda pair: (-pair[1]["weight"], pair[0]))
                  ][:MAX_EDGE_EXPORT],
        "candidates": sorted(
            [{"name": entry["name"], "count": entry["count"], "r": entry["r"],
              "o": entry["o"], "chapters": len(entry["chapters"]),
              "frames": sorted(entry["frames"]), "first_ch": entry["first_ch"],
              "origin": origin_for(entry, defs_by_name),
              "confidence": confidence_for(entry, degree, defs_by_name),
              "samples": entry["samples"][:1]}
             for entry in list(kept.values()) + list(dropped.values())],
            key=lambda item: (item["confidence"], item["name"])),
        "warnings": warnings,
    }
