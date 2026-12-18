"""章节标题的识别规则、自动探测打分与切分。

规则库共 18 条，覆盖网文常见的章标题形态：带章号的、不带章号的、
数字或大写数字加分隔符的、英文 Chapter 的、带方括号或星号的、双标题的。
每条规则给出「整行命中即一章」的正则，探测时统计命中数并做章长校验，
选中一条后按命中行切分正文。

自动探测顺序：启用规则按命中数降序排列，逐条做章长校验，
第一条通过校验的规则胜出；全部不合格则退回固定字数兜底。
"""

from __future__ import annotations

import re

from novel_atlas.core.textnum import cn2int

# 数量字符集：阿拉伯数字与中文数字（含大写、廿、卅）
DIGIT_SET = r"[\d〇零一二两三四五六七八九十百千万壹贰叁肆伍陆柒捌玖拾佰仟廿卅]"
# 章标题锚点：结构性标题词 + 「第X章/节/卷/集/部/篇」；负向断言排除正文里
# 的同形词（章节课、集合、部队、篇章……）
CHAPTER_ANCHOR = (
    r"(?:序章|序言|卷首语|扉页|楔子|正文(?!完|结)|终章|后记|尾声|番外|"
    rf"第?\s{{0,4}}{DIGIT_SET}+?\s{{0,4}}"
    r"(?:章|节(?!课)|卷|集(?![合和])|部(?![分赛游])|篇(?!张)))"
)
# 含「回」「场」「话」的宽松锚点，用于古典与轻小说体裁
LOOSE_ANCHOR = (
    r"(?:序章|楔子|正文(?!完|结)|终章|后记|尾声|番外|"
    rf"第?\s{{0,4}}{DIGIT_SET}+?\s{{0,4}}"
    r"(?:章|节(?!课)|卷|集(?![合和])|部(?![分赛游])|"
    r"回(?![合来事去])|场(?![和合比电是])|话|篇(?!张)))"
)
# 简介类前置标题词
INTRO_WORDS = r"(?:内容|文章)?简介|文案|前言"
# 行首最多允许的前导空白
LEAD_BLANK = r"[ 　\t]{0,4}"
# 行尾最多允许的尾随空白
TRAIL_BLANK = r"[ 　\t]{0,4}"

TITLE_MAX = 160           # 超过此长度的行按正文或水印处理，不当标题
MAX_GAP_CHARS = 102400    # 相邻标题间隔超过此值即判该规则失效
MIN_AVG_CHAPTER = 50      # 平均章长低于此值判为误匹配

# 规则表：(规则名, 正则, 是否参与自动探测)
RULES = [
    ("toc_nospace", re.compile(rf"(?<=[　\s]){CHAPTER_ANCHOR}.{{0,30}}$"), True),
    ("toc_head", re.compile(rf"^{LEAD_BLANK}{CHAPTER_ANCHOR}.{{0,30}}$"), True),
    ("toc_intro", re.compile(
        rf"(?<=[　\s])(?:{INTRO_WORDS}|序章|楔子|终章|后记|尾声|番外|"
        rf"第?\s{{0,4}}{DIGIT_SET}+?\s{{0,4}}"
        r"(?:章|节(?!课)|卷|集(?![合和])|部(?![分赛游])|"
        r"回(?![合来事去])|场(?![和合比电是])|篇(?!张))).{0,30}$"), False),
    ("toc_classic", re.compile(rf"^{LEAD_BLANK}{LOOSE_ANCHOR}.{{0,30}}$"), False),
    ("toc_digits", re.compile(r"(?<=[　\s])\d+\.?[ 　\t]{0,4}$"), False),
    ("toc_num_sep", re.compile(rf"^{LEAD_BLANK}\d{{1,5}}[：:,.， 、_—\-].{{1,30}}$"), True),
    ("toc_cn_sep", re.compile(
        rf"^{LEAD_BLANK}(?:序章|序言|卷首语|扉页|楔子|正文(?!完|结)|终章|后记|尾声|番外|"
        r"[〇零一二两三四五六七八九十百千万壹贰叁肆伍陆柒捌玖拾佰仟]{1,8})"
        r"[ 、_—\-].{1,30}$"), True),
    ("toc_body", re.compile(rf"^{LEAD_BLANK}正文[ 　]{{1,4}}.{{0,20}}$"), True),
    ("toc_english", re.compile(
        rf"^{LEAD_BLANK}(?:[Cc]hapter|[Ss]ection|[Pp]art|ＰＡＲＴ|[Nn][oO]\.|"
        r"[Ee]pisode|" + INTRO_WORDS +
        r"|序章|楔子|正文(?!完|结)|终章|后记|尾声|番外)\s{0,4}\d{1,4}.{0,30}$"), True),
    ("toc_english_pure", re.compile(
        rf"^{LEAD_BLANK}(?:[Cc]hapter|[Ss]ection|[Pp]art|ＰＡＲＴ|[Nn][Oo]\.|"
        r"[Ee]pisode)\s{0,4}\d{1,4}.{0,30}$"), False),
    ("toc_bracket", re.compile(
        rf"(?<=[\s　])[【〔〖「『〈［\[（(](?:第|[Cc]hapter){DIGIT_SET}{{1,10}}"
        r"[章节][】〕〗」〉］\]）)]?.{0,20}$"), True),
    ("toc_pair", re.compile(
        rf"^{LEAD_BLANK}(?:[\[〈「『〖〔《（【\(].{{1,30}}[\\)】）》〕〗』」〉\]]?|"
        + INTRO_WORDS +
        r"|序章|楔子|正文(?!完|结)|终章|后记|尾声|番外)[ 　]{0,4}$"), False),
    ("toc_star", re.compile(
        rf"^{LEAD_BLANK}(?:[☆★✦✧].{{1,30}}|" + INTRO_WORDS +
        r"|序章|楔子|正文(?!完|结)|终章|后记|尾声|番外)[ 　]{0,4}$"), True),
    ("toc_suffix", re.compile(
        rf"^{LEAD_BLANK}(?:{INTRO_WORDS}|序章|序言|卷首语|扉页|楔子|"
        rf"正文(?!完|结)|终章|后记|尾声|番外|[卷章]{DIGIT_SET}{{1,8}})"
        r"[ 　]{0,4}.{0,30}$"), True),
    ("toc_flat", re.compile(r"^\S.{1,20}$"), False),
    ("toc_double_fwd", re.compile(
        rf"^{LEAD_BLANK}第{DIGIT_SET}{{1,8}}章.{{0,30}}$"
        rf"(?=[\s　]{{0,8}}第{DIGIT_SET}{{1,8}}章)"), False),
    ("toc_double_back", re.compile(rf"^{LEAD_BLANK}第{DIGIT_SET}{{1,8}}章.{{0,30}}$"), False),
    ("toc_title_num", re.compile(
        r"^.{1,20}[(（][\d〇零一二两三四五六七八九十百千万壹贰叁肆伍陆柒捌玖拾佰仟]{1,8}"
        r"[)）][ 　\t]{0,4}$"), True),
]

# 规则名 → 展示用中文名（命令行与诊断展示共用）
RULE_DESC = {
    "toc_nospace": "目录(去空白)",
    "toc_head": "目录",
    "toc_intro": "目录(匹配简介)",
    "toc_classic": "目录(古典备用)",
    "toc_digits": "数字标题",
    "toc_num_sep": "数字 分隔符 标题",
    "toc_cn_sep": "大写数字 分隔符 标题",
    "toc_body": "正文 标题",
    "toc_english": "Chapter 序号 标题",
    "toc_english_pure": "Chapter(去简介)",
    "toc_bracket": "【第X章】标题",
    "toc_pair": "特殊符号 标题(成对)",
    "toc_star": "特殊符号 标题(单个)",
    "toc_suffix": "章/卷 序号 标题",
    "toc_flat": "顶格标题",
    "toc_double_fwd": "双标题(前向)",
    "toc_double_back": "双标题(后向)",
    "toc_title_num": "标题(序号)",
}

RULE_NAMES = [name for name, _, _ in RULES]

# 出现在标题位置时视为噪音的词
NOISE_LINE = re.compile(
    r"(声明|版权所有|仅供试读|请删除|文学社区|小说网|最新网址|"
    r"本章未完|点击下一页|手机用户请|求月票|求推荐票|求订阅|"
    r"章节错误|字数统计)")

# 标题尾部水印：站点名、网址、未完提示、字数统计
TRAIL_WATERMARK = re.compile(
    r"[\s　]*(?:最新网址|请记住|手机阅读|小说网|首发|"
    r"第[一二三四五六七八九十\d]+章未完|字数[:：]?\d+|"
    r"www\.\S+|https?://\S+).*$")

# 句末标点：以这些标点收尾的多半是正文行
SENTENCE_END = ("。", "！", "？", "；", "…")
# 真正的章节锚点（用于区分正文行与章标题行）
REAL_CHAPTER_MARK = re.compile(rf"第?\s*{DIGIT_SET}+?\s*[章节回卷部集篇]")

# 原文章号抽取：优先章/节/回，其次集/篇，卷/部只作兜底
_NUMBER_UNITS = ("章节回", "集篇", "卷部")
_NUMBER_PROBES = [re.compile(rf"第?\s*({DIGIT_SET}+?)\s*[{units}]") for units in _NUMBER_UNITS]

_RANGE = re.compile(r"(?:ch)?(\d+)?-(?:ch)?(\d+)?")


def trim_title(line):
    """剥掉标题尾部的站点水印。"""
    return TRAIL_WATERMARK.sub("", line.strip()).strip()


def title_number(line):
    """从标题行里抽原文章号，抽不到返回 ``None``。

    「第十卷 新卷 第3章」要先拿到 3 而不是 10，所以章/节/回优先，卷/部兜底。
    """
    for probe in _NUMBER_PROBES:
        match = probe.search(line)
        if match:
            return cn2int(match.group(1))
    return None


def scan_hits(lines, pattern):
    """整行命中即一章；标题取整行原文，章号另行抽取。"""
    hits = []
    for index, line in enumerate(lines):
        title_line = trim_title(line)
        if not title_line or len(title_line) > TITLE_MAX:
            continue
        if NOISE_LINE.search(title_line):
            continue
        # 行首补一个空格，等价于在全文上匹配时的前导空白语义
        match = pattern.search(" " + title_line)
        if not match:
            continue
        # 以句末标点收尾且不含真章节锚点的，是正文行而非标题
        if title_line.endswith(SENTENCE_END) and not REAL_CHAPTER_MARK.search(title_line):
            continue
        title = match.group().strip()
        hits.append({
            "line": index,
            "num": title_number(title),
            "title": title,
            "vol": None,
            "volname": None,
        })
    return hits


def chapter_gaps_ok(hits, lines):
    """章长校验：相邻标题间隔过宽判规则失效，平均章长过短判误匹配。"""
    gaps = []
    for earlier, later in zip(hits, hits[1:]):
        gap = sum(len(text) for text in lines[earlier["line"] + 1:later["line"]])
        if gap > MAX_GAP_CHARS:
            return False
        gaps.append(gap)
    if gaps and sum(gaps) / len(gaps) < MIN_AVG_CHAPTER:
        return False
    return True


def choose_rule(lines, forced=None):
    """选出切分规则。返回 ``(规则名, 中文名, 命中列表, 诊断表)``。"""
    diagnostics = []
    candidates = []
    for name, pattern, enabled in RULES:
        if forced and name != forced:
            continue
        if not forced and not enabled:
            continue
        hits = scan_hits(lines, pattern)
        count = len(hits)
        entry = {"mode": name, "desc": RULE_DESC.get(name, name),
                 "hits": count, "score": count}
        diagnostics.append(entry)
        if count >= 3:
            candidates.append((count, name, hits, entry))
    candidates.sort(key=lambda item: -item[0])

    if forced:
        # 用户明确指定的规则不做章长校验
        for count, name, hits, entry in candidates:
            return name, entry["desc"], hits, diagnostics
        return forced, RULE_DESC.get(forced, forced), [], diagnostics

    for count, name, hits, entry in candidates:
        if chapter_gaps_ok(hits, lines):
            return name, entry["desc"], hits, diagnostics
    return None, "", [], diagnostics


def absorb_volume_titles(hits, lines):
    """两个标题之间没有正文时，前一个是卷标题：记下卷名并移出章表。"""
    chapters = []
    pending_volume = None
    for index, hit in enumerate(hits):
        next_line = hits[index + 1]["line"] if index + 1 < len(hits) else len(lines)
        between = [text.strip() for text in lines[hit["line"] + 1:next_line] if text.strip()]
        if not between:
            pending_volume = hit["title"]
            continue
        if pending_volume:
            hit["volname"] = pending_volume
            pending_volume = None
        chapters.append(hit)
    return chapters


def deduplicate_hits(hits, lines):
    """按行序去重，返回 ``(命中列表, 被吸收列表)``。"""
    seen = set()
    ordered = []
    for hit in sorted(hits, key=lambda item: item["line"]):
        if hit["line"] in seen:
            continue
        seen.add(hit["line"])
        ordered.append(hit)
    return ordered, []


def parse_chapter_range(value):
    """解析 ``ch1-ch50`` / ``1-50`` / ``ch50-`` / ``-ch50``。"""
    text = value.strip().lower().replace(" ", "")
    match = _RANGE.fullmatch(text)
    if not match or (not match.group(1) and not match.group(2)):
        raise SystemExit(f"--range 格式错误：{value}（示例：ch1-ch50、ch50-、-ch50）")
    start = int(match.group(1)) if match.group(1) else 1
    end = int(match.group(2)) if match.group(2) else 10 ** 9
    if end < start:
        raise SystemExit(f"--range 起止章号颠倒：{value}")
    return start, end


def split_by_length(lines, target_chars=3000):
    """识别不到章节时的兜底：按累计字数切。"""
    blocks, buffer, count = [], [], 0
    for line in lines:
        buffer.append(line)
        count += len(line)
        if count >= target_chars:
            blocks.append(buffer)
            buffer, count = [], 0
    if buffer:
        blocks.append(buffer)
    return [
        {"line": -1, "num": index, "title": f"第 {index} 段",
         "vol": None, "volname": None, "_body": "\n".join(block)}
        for index, block in enumerate(blocks, 1)
    ]


def identify(lines, forced=""):
    """选规则并整理命中。

    返回 ``(规则名, 中文名, 命中列表, 诊断表, 是否兜底, 被吸收列表)``。
    """
    if forced:
        if forced not in RULE_NAMES:
            raise SystemExit(f"未知模式 {forced}，可选：{RULE_NAMES}")
        name, desc, hits, diagnostics = choose_rule(lines, forced=forced)
        hits = absorb_volume_titles(hits, lines)
    else:
        name, desc, hits, diagnostics = choose_rule(lines)
        if hits:
            hits = absorb_volume_titles(hits, lines)
        if not hits:
            name, desc, hits = "fallback", "固定字数兜底", []

    absorbed = []
    if hits:
        hits, absorbed = deduplicate_hits(hits, lines)
    return name, desc, hits, diagnostics, not hits, absorbed
