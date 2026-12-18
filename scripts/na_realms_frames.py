"""境界扫描的元词汇、句式框架与定义句拆解。

代码只认「等级」这个概念的元词汇与单位量词，不认任何具体境界名；
具体名字全部来自语料，由扫描器负责召回。
"""

from __future__ import annotations

import re

from novel_atlas.core.textnum import ENUM_VERB, LEVEL_META, PUNCT, clean_candidate, cn2int

SCHEMA_VERSION = 3
OVERRIDES_SCHEMA = "realms-overrides/1"
SCAN_FILE = "realms.scan.json"
OVERRIDES_FILE = "realms.overrides.json"
REALMS_FILE = "realms.json"
BACKUP_FILE = "realms.v1.json"

# 汉语里表示等级单位的量词，不是具体境界名
UNIT = r"(?:转|品|阶|重|层|星|段|级|劫|境|期)"
# 数量（含中文数字、阿拉伯数字、廿卅这类合写）
NUM = r"[一二三四五六七八九十百千零〇两\d廿卅]{1,4}"

# ---- 句式框架 --------------------------------------------------------------

FRAMES = {
    # 定义框架：把整条链列出来
    "count": re.compile(rf"({NUM})\s*(?:大|个|种|重)?\s*{LEVEL_META}"),
    # 定义框架：只用来定位主语起点，取条目在 enum_items
    "enum": re.compile(
        r"(?:分为|划分为|分成|分作|依次是|分别是|从低到高|由低到高|从高到低|由高到低)"
        r"[：:]?\s*([^。；]{4,200})"),
    "stage": re.compile(r"每一?\s*[^，。]{0,12}?\s*(?:又|还)?\s*分(?:为)?\s*([^。；]{2,100})"),
    # 不带「每」的小境界句：要求「分」前面那截本身是等级词，
    # 否则「功法分为上中下三品」也会进来
    "stage_named": re.compile(
        rf"([\u4e00-\u9fa5]{{2,6}}(?:{UNIT}))\s*(?:之?中)?\s*(?:又|还)?\s*分(?:为|作|成)"
        r"\s*([^。；]{2,100})"),
    "direction": re.compile(r"(由低到高|从低到高|由高到低|从高到低)"),
    # 关系框架：给出两两先后
    "above": re.compile(
        r"([\u4e00-\u9fa5A-Za-z0-9]{1,8})\s*(?:之上|以上)\s*(?:是|便是|为|就是)\s*"
        r"([\u4e00-\u9fa5A-Za-z0-9]{1,8})"),
    "below": re.compile(
        r"([\u4e00-\u9fa5A-Za-z0-9]{1,8})\s*(?:之下|以下)\s*(?:是|便是|为|就是)\s*"
        r"([\u4e00-\u9fa5A-Za-z0-9]{1,8})"),
    "fromto": re.compile(
        r"从\s*([\u4e00-\u9fa5A-Za-z0-9]{1,8})\s*(?:一路|修炼|突破|晋升)?\s*"
        r"(?:到|至)\s*([\u4e00-\u9fa5A-Za-z0-9]{1,8})"),
    "break": re.compile(
        r"(?:突破|晋升|进阶|踏入|迈入|升至|升入|达到)\s*(?:到|至|入|了)?\s*"
        r"([\u4e00-\u9fa5A-Za-z0-9]{1,8})"),
    "reach": re.compile(
        rf"{LEVEL_META}\s*(?:已|已经)?\s*(?:达到|达|是|为)\s*([\u4e00-\u9fa5A-Za-z0-9]{{1,8}})"),
    # 形态框架
    "cardinal": re.compile(rf"(?:第\s*)?({NUM})\s*({UNIT})"),
    "prefix_seq": re.compile(r"(序列)\s*([0-9一二三四五六七八九十百零〇]{1,3})"),
    "suffix": re.compile(rf"([\u4e00-\u9fa5]{{1,6}})(?:{UNIT})"),
}

STRONG_FRAMES = {"count", "enum", "stage", "above", "below", "fromto", "prefix_seq"}

# 境界语境只收强语义词。「修炼」「战力」几乎每页都有，算进来等于没有筛选
REALM_CONTEXT_RE = re.compile(rf"{LEVEL_META}|突破|晋升|进阶|踏入|迈入|跌落|瓶颈")

# 「只剩 X 这一层」——枚举链的尾巴常这么写，补一条单点召回
ONLY_RE = re.compile(
    r"(?:只剩|只剩下|只有|仅有|仅|只)\s*(?:下|剩下)?\s*"
    r"([\u4e00-\u9fa5]{2,6}?)(?:这一|一)?(?:层|级|阶|境|重|道)?")

# 功法名：以功/诀/经/法/术/典/篇结尾的 2-4 字词，只用于把「第X层」判成功法层级
TECH_RE = re.compile(r"[\u4e00-\u9fa5]{2,4}(?:功|诀|经|法|术|典|篇)")
# 功法名紧贴在层级数字前才算「这是功法层」；放宽到整句会把普通用词也算成功法
TECH_ADJ_RE = re.compile(
    r"[\u4e00-\u9fa5]{2,4}(?<![已曾都就刚便也还正才])(?:功|诀|经|篇|术|典|法)\s*的?\s*第?\s*$")
# 副词 + 功法语素的假功法：只排除紧邻的少数高频副词，不做词表
TECH_MORPHEME = ("功", "诀", "经", "法", "术", "篇", "典")

NUM_UNIT_RE = re.compile(rf"^({NUM})({UNIT})$")
QUOTE_RE = re.compile(r"^ch(\d+)(?::p(\d+))?$")

COUNT_PHRASE_RE = re.compile(
    rf"(?:一共|共有|总共|合计|共)?有?(?:划分|分)?(?:为|成|作)?\s*{NUM}\s*(?:大|个|种)?"
    rf"(?:{UNIT}(?:小)?(?:境界|层次|等级|阶段)?|境界|层次|等级|阶段)$")
DIRECTION_PHRASE_RE = re.compile(
    r"^(?:依次|分别)$|(?:从|由)(?:低|高|下|上)到(?:高|低|上|下)$")

STRONG_ENUM_VERB_RE = re.compile(
    r"分为|划分为|分成|分作|分别是|依次是|依次为|从低到高|由低到高|从高到低|由高到低|包括|包含|共分")
# 「数字 + 等级单位」：等级列表后面几乎总跟着它；门派、宝物列表后面跟的是别的量词
LEVEL_QTY_RE = re.compile(rf"[一二三四五六七八九十百零〇\d]+\s*(?:大|个|种|名)?\s*(?:{UNIT})")
# 「三阶又分初期、中期、后期三个小境界」——不是「每一…」句式，靠尾巴认
STAGE_TAIL_RE = re.compile(r"(?:个|种)\s*(?:小)?(?:境界|阶段|层次|等级)")
STAGE_ANY_RE = re.compile(r"分(?:为)?\s*([^。；]{2,60})")
UNIT_CHARS = "转品阶重层星段级劫境期"
# 枚举条目里出现这些虚词说明它不是名词而是半句话
ITEM_NOISE_RE = re.compile(r"(分|是|为|有|包括|包含|依次|分别|共|又|还|等|则|并|但|而且)")


def family_subject(sentence, end):
    """从定义句里取主语作可比域名。取不到返回空串，由分族逻辑命名。"""
    head = re.split(r"[，,：:；;、]", sentence[:end].rstrip("，,：:；;、"))[-1]
    head = COUNT_PHRASE_RE.sub("", head)
    head = DIRECTION_PHRASE_RE.sub("", head)
    # 先剥后缀再删虚词：「修为」里的「为」是词的一部分，先删虚词会留下「修」
    head = re.sub(r"(境界|修为|体系|等级|实力|阶位|品级|层次|道行)$", "", head)
    head = re.sub(r"(一共|共有|总共|合计|分为|划分|依次|分别|从低到高|由低到高|"
                  r"从高到低|由高到低|有|是|为|了|的|其|在|中|内|共|下|上)", "", head)
    head = head.strip(PUNCT)
    return head[-8:] if 2 <= len(head) <= 8 else ""


def looks_like_technique(items, subject=""):
    """一个可比域是不是功法层级：看条目或族名本身带功法语素。"""
    if subject and subject.endswith(TECH_MORPHEME):
        return True
    return any(item.endswith(TECH_MORPHEME) for item in items)


def enum_items(sentence):
    """从一句里取有序枚举。

    真实文本几乎不写「境界分为 A、B、C」这种教科书句式，更多是
    「下境界包括了 A、B、C 等五层，中境界有 D、E、F 三层」。所以按小句切，
    只处理「本小句含元词汇」或「整句含元词汇且本小句带枚举动词」的小句——
    否则一句话里的帮派名、物品名只要同句出现「境界」二字就会被当成等级链。

    这里只管召回，不追求精确：拿不准的先收进来，等级链对不对交给后面的复核。
    """
    items = []
    if not re.search(LEVEL_META, sentence):
        return items
    # 冒号不分小句：列表常在冒号后面
    for clause in re.split(r"[，。；]", sentence):
        if not clause:
            continue
        if not (re.search(LEVEL_META, clause) or STRONG_ENUM_VERB_RE.search(clause)):
            continue
        # 只有量词才算定义句：否则「包括 A、B 等人都只有 X 修为」会把一串人名当成等级链。
        # 量词也常写在上一小句，所以带强枚举动词的小句自己没有量词时看整句。
        if not LEVEL_QTY_RE.search(clause) and not (
                STRONG_ENUM_VERB_RE.search(clause) and LEVEL_QTY_RE.search(sentence)):
            continue
        parts = clause.split("、")
        if len(parts) < 2:
            continue
        for index, segment in enumerate(parts):
            if index == 0:
                # 第一段带着主语和动词，先剥掉再当条目
                segment = re.split(r"[：:]", ENUM_VERB.split(segment)[-1])[-1]
            for piece in re.split(r"直至|直到|以至|一直到", segment):
                piece = re.sub(r"等.*$", "", piece)
                # 去掉「大乘三层」「结丹三个境界」这种尾巴，但保「一阶」：
                # 只有前面还有 ≥2 个汉字时才剥，否则会把数词族本身剥成空串
                tail = re.match(
                    rf"^([\u4e00-\u9fa5]{{2,}}?)[一二三四五六七八九十百零〇\d]+"
                    r"(?:大|个|种)?(?:层|级|阶|重|品|境|道|境界|阶段|层次|等级)$", piece)
                if tail:
                    piece = tail.group(1)
                candidate = clean_candidate(piece)
                if candidate and candidate not in items and not ITEM_NOISE_RE.search(candidate):
                    items.append(candidate)
    for match in ONLY_RE.finditer(sentence):
        candidate = clean_candidate(match.group(1))
        if candidate and candidate not in items:
            items.append(candidate)
    # 「序列 9 … 序列 0」这类前缀族不含等级量词，单独认：同一句里 ≥3 个才算链
    if len(items) < 2:
        sequences = [(cn2int(match.group(2)), f"序列{cn2int(match.group(2))}")
                     for match in FRAMES["prefix_seq"].finditer(sentence)]
        sequences = [(value, name) for value, name in sequences if value is not None]
        if len(sequences) >= 3:
            sequences.sort(key=lambda pair: -pair[0])   # 数字越大越弱
            items = [name for _, name in sequences]
    return [item for item in items if not item.startswith("第")]
