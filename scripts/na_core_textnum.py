"""中文数量解析、句子切分与候选词清洗。

这一层不属于任何一本书的业务，属于中文文本本身：数量解析、句子边界、
证据坐标的段号口径、以及把半句话清洗成候选词。多个上层模块共用同一份口径，
避免同一本书在不同流程里得到两套解析结果。

两条容易踩的口径：

- :func:`cn2int` 返回 ``None`` 表示「这不是一个数量」——解析失败与数值零归到一起。
  调用方一律用 ``is None`` 判断，不要把 0 当作合法数值使用。
- :func:`coord` 的段号优先按空行计，没有空行时退回按换行计。证据坐标 ``chN:pM``
  与原文检索的段落口径共用这一套。
"""

from __future__ import annotations

import re

# 表示「等级」这一概念的元词汇，不是任何具体的境界名。
# 候选清洗用它把「境界」「修为」这类词本身剔出候选。
LEVEL_META = r"(?:境界|修为|实力|等级|阶位|品级|层次|道行)"

_DIGIT_VALUE = {
    "零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4,
    "五": 5, "六": 6, "七": 7, "八": 8, "九": 9,
    "壹": 1, "贰": 2, "叁": 3, "肆": 4, "伍": 5,
    "陆": 6, "柒": 7, "捌": 8, "玖": 9, "廿": 20, "卅": 30,
}
_UNIT_VALUE = {
    "十": 10, "百": 100, "千": 1000, "万": 10000,
    "拾": 10, "佰": 100, "仟": 1000, "萬": 10000,
}
_ARABIC_TO_CN = dict(zip("0123456789", "零一二三四五六七八九"))

_SENTENCE = re.compile(r"[^。！？\n]+")

PUNCT = "，。；：、！？“”‘’《》〈〉【】（）()「」『』…—·,.;:!?\"' \t\u3000"

# 候选清洗用的通用汉语虚词，不是任何词表。
_HEAD_FILLERS = (
    "到", "至", "入", "了", "的", "是", "为", "在", "从", "向", "于",
    "把", "将", "被", "便", "就", "已", "又", "再", "才", "都", "也",
    "和", "与", "及", "或", "这", "那", "其", "之", "所", "以", "而",
    "但", "却", "则", "若", "如", "此", "某", "个", "位", "名", "种",
    "股", "道", "丝", "缕",
)
_TAIL_FILLERS = (
    "的", "了", "着", "过", "之", "者", "们", "等", "罢", "吧", "呢",
    "啊", "呀", "么", "后", "前", "时", "处", "上", "下", "中", "里",
    "内", "外", "间", "地", "得",
)

# 枚举小句的列举动词：截掉动词之前的主语，避免把「下境界包括了炼气」整段当成一个条目。
# 长词必须排在前面，「划分为」要整词命中，不能被单字的「为」先截断。
ENUM_VERB = re.compile(
    r"(?:包括|包含|划分为|分为|分成|分作|共分|依次为|依次是|分别是|有|是|为)")

_PAREN_NOTE = re.compile(r"[（(][^）)]*[）)]")
_ITEM_SPLIT = re.compile(r"[、，,；;/]|(?:和|与|及)(?=[\u4e00-\u9fa5]{1,4}$)")


def cn2int(text):
    """中文数量转整数：``一千二百三十四`` → 1234，``12`` → 12，``廿1`` → 21。

    中文单位与阿拉伯数字混写（「十2章」「廿3回」）在网文里很常见，先把阿拉伯
    数字逐位映射成汉字再统一解析，避免整串解析失败。

    两个口径：

    - 没有单位的一串数位按**累加**算（「七八层」= 15），不是「最后一位生效」。
      网文里这种连写基本都是范围（三四级、七八层），数值怎么算都不精确；
      但下游的取舍建立在这个值上，换口径会让同一本书得到另一套结果。
    - 结果零与解析失败都返回 ``None``：「零级」「零转」不是一个数量，
      调用方不该拿到一个看起来合法的 0。
    """
    text = (text or "").strip()
    if not text:
        return None
    if text.isdigit():
        return int(text)
    text = re.sub(r"\d", lambda m: _ARABIC_TO_CN[m.group()], text)
    total = section = 0
    for char in text:
        if char in _DIGIT_VALUE:
            section += _DIGIT_VALUE[char]
        elif char in _UNIT_VALUE:
            unit = _UNIT_VALUE[char]
            section = (section or 1) * unit
            if unit >= 100:
                total += section
                section = 0
        else:
            return None
    return (total + section) or None


def int2cn(number):
    """整数转中文数量，覆盖 0–99。"""
    digits = "零一二三四五六七八九"
    if number < 10:
        return digits[number]
    if number < 20:
        return "十" + (digits[number % 10] if number % 10 else "")
    if number < 100:
        return digits[number // 10] + "十" + (digits[number % 10] if number % 10 else "")
    return str(number)


def iter_sentences(text):
    """按句切分并给出句首偏移；换行同样算断句。"""
    for match in _SENTENCE.finditer(text):
        sentence = match.group(0).strip()
        if sentence:
            yield match.start() + match.group(0).find(sentence), sentence


def coord(text, offset, chapter):
    """句首偏移 → ``chN:pM``。优先按空行计段，没有空行时退回按换行计段。"""
    head = text[:max(offset, 0)]
    blanks = head.count("\n\n")
    paragraph = blanks + 1 if blanks else head.count("\n") + 1
    return f"ch{chapter}:p{paragraph}"


def split_items(value):
    """把枚举或小境界列表切成条目。"""
    value = _PAREN_NOTE.sub("", value or "")
    items = []
    for part in _ITEM_SPLIT.split(value):
        part = (part or "").strip(" 　\t：:")
        # 条目自带的列举动词先剥掉（「分别是初阶」「依次为甲」）
        part = ENUM_VERB.split(part)[-1].strip(" 　\t：")
        if part:
            items.append(part)
    return items


def clean_candidate(value):
    """候选词清洗：去虚词、去标点、限长。

    不做语义黑名单：某个词是境界还是宗门，靠句式框架、关系边与人工判断区分。
    """
    if not value:
        return ""
    value = value.strip(PUNCT)
    changed = True
    while changed and value:
        changed = False
        for filler in _HEAD_FILLERS:
            if value.startswith(filler) and len(value) > len(filler):
                value = value[len(filler):]
                changed = True
                break
        for filler in _TAIL_FILLERS:
            if value.endswith(filler) and len(value) > len(filler):
                value = value[:-len(filler)]
                changed = True
                break
    value = value.strip(PUNCT)
    if not (2 <= len(value) <= 6):
        return ""
    if re.search(LEVEL_META, value):
        return ""
    if value.isdigit():
        return ""
    if all(char in PUNCT for char in value):
        return ""
    return value
