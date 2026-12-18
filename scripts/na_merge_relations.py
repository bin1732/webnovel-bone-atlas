"""关系归并：重映射实体标识，按「无序实体对 + 类型」去重，证据取并集。

关系在数据模型里是**无向边**：两端只表示是谁，不表示方向。批次各自独立抽取，
同一件事换个语序写、或后续批次补一条新证据，都会再产生一条记录，所以去重键
必须丢掉方向：反向声明合并成一条，同向重复也合并成一条且证据取并集。
"""

from __future__ import annotations

from novel_atlas.core.book import CONFIDENCE_OF, CONFIDENCE_RANK
from novel_atlas.core.refs import resolve_value

DEFAULT_WEIGHT = 0.5


def _evidence_key(evidence):
    """证据去重键：优先按坐标加原文片段，非对象时退回其字面形式。"""
    if isinstance(evidence, dict):
        return (str(evidence.get("coordinate") or ""), str(evidence.get("quote") or ""))
    return ("", repr(evidence))


def merge_relations(batches, index):
    """重映射标识，按无序实体对加类型去重。

    取值口径：

    - 权重取**最大**；
    - 置信度取**最差**：同一关系被两批各抽到一次、其中一次标了低置信，
      合并结果就该是低置信——否则低置信样本会在合并时被高置信那条吃掉，
      人工复核永远看不到它；
    - 首现章取**最小**：与「首现章取文本首次出现」的口径一致；
    - 证据取**并集**：关系可以被后续批次补证据，丢一条就少一处溯源。

    保留的那条记录沿用权重最大的那份的其他字段，两端也原样留着——
    书写顺序不承载语义，不必归一化。
    """
    best, worst, firsts = {}, {}, {}
    evidences, seen_evidence = {}, {}
    order = []

    for _, batch in batches:
        for relation in batch.get("relations", []):
            # 端点可以写标识，也可以写正名；范围与写法由引用契约决定
            source = resolve_value(index, "relations.s", relation.get("s")) or relation.get("s")
            target = resolve_value(index, "relations.t", relation.get("t")) or relation.get("t")
            if not source or not target or source == target:
                continue
            key = (tuple(sorted((source, target))), relation.get("type"))
            weight = relation.get("weight")
            weight = (DEFAULT_WEIGHT if not isinstance(weight, (int, float))
                      else max(0.0, min(1.0, float(weight))))

            if key not in best:
                order.append(key)
            record = dict(relation)
            record["s"], record["t"], record["weight"] = source, target, weight
            if key not in best or weight > best[key]["weight"]:
                best[key] = record

            confidence = CONFIDENCE_RANK.get(relation.get("confidence"))
            if confidence is not None:
                worst[key] = min(worst.get(key, confidence), confidence)

            chapter = relation.get("first_ch")
            if isinstance(chapter, int) and not isinstance(chapter, bool):
                firsts[key] = min(firsts.get(key, chapter), chapter)

            evidence = relation.get("evidence")
            if isinstance(evidence, list) and evidence:
                bucket = evidences.setdefault(key, [])
                keys = seen_evidence.setdefault(key, set())
                for item in evidence:
                    item_key = _evidence_key(item)
                    if item_key in keys:
                        continue
                    keys.add(item_key)
                    bucket.append(item)

    out = []
    for key in order:
        record = best[key]
        if key in worst:
            record["confidence"] = CONFIDENCE_OF[worst[key]]
        if key in firsts:
            record["first_ch"] = firsts[key]
        if key in evidences:
            record["evidence"] = evidences[key]
        out.append(record)
    return out
