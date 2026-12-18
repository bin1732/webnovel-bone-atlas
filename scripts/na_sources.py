"""源文件定位、书名解析和全文字数统计。"""

from __future__ import annotations

import re
from pathlib import Path

FRONT_MATTER_FILE = "front-matter.txt"
FRONT_HEAD_CHARS = 800
BLURB_SCAN_CHARS = 4000
BLURB_ENOUGH_CHARS = 180
MAX_BLURB_CHARS = 160
SOURCE_ENCODINGS = ("utf-8-sig", "utf-8", "gb18030", "gbk", "big5", "utf-16")
SOURCE_SAMPLE = 8000
CJK_RATIO_FLOOR = 0.15

_LABEL_RE = r"^\s*{label}\s*[：:]\s*(.+?)\s*$"
_BLURB_HEAD_RE = re.compile(r"^\s*(?:内容|文章)?简介[ \t]*[：:][ \t]*(.*)$", re.M)
_BLURB_STOP_RE = re.compile(
    r"^\s*(?:整理说明|扫书报告|作品相关|作者的话|正文|声明|版权|来源|类型|女主|个人评价|书名|作者)"
    r"\s*[：:]")
_BRACKET_NOTE = re.compile(r"【[^】]*】")
_AUTHOR_LABEL = re.compile(r"作者[：:]\s*(.*)$")
_WHITESPACE = re.compile(r"\s")
_BLANK_RUN = re.compile(r"[ \t]+")


def parse_front_matter(book_dir):
    """从书目录的书名页取「书名：」「作者：」。

    源文件名经常是规范化后的代号，照它取名，页面上就会出现一个没人认识的书名。
    正文前的书名页才是作者写的那个名字。
    """
    target = Path(book_dir) / FRONT_MATTER_FILE
    if not target.is_file():
        return "", ""
    head = target.read_text(encoding="utf-8", errors="replace")[:FRONT_HEAD_CHARS]

    def grab(label):
        match = re.search(_LABEL_RE.format(label=label), head, re.M)
        return match.group(1) if match else ""

    return grab("书名"), grab("作者")


def parse_blurb(book_dir):
    """从书名页的「内容简介」提取首页导语。

    书名页往往还混着整理说明、扫书报告和来源链接；只取简介小节，
    遇到空行或下一个小节标题就停。没有简介时返回空串，由调用方回退默认文案。
    """
    target = Path(book_dir) / FRONT_MATTER_FILE
    if not target.is_file():
        return ""
    text = target.read_text(encoding="utf-8", errors="replace")[:BLURB_SCAN_CHARS]
    head = _BLURB_HEAD_RE.search(text)
    if not head:
        return ""

    chunks = []
    inline = head.group(1).strip()
    if inline:
        chunks.append(inline)
    for line in text[head.end():].splitlines():
        stripped = line.strip(" \t　")
        if not stripped:
            if chunks:
                break
            continue
        if _BLURB_STOP_RE.match(stripped):
            break
        chunks.append(stripped)
        if len(" ".join(chunks)) >= BLURB_ENOUGH_CHARS:
            break

    blurb = _BLANK_RUN.sub(" ", "".join(chunks)).strip()
    if len(blurb) > MAX_BLURB_CHARS:
        blurb = blurb[:MAX_BLURB_CHARS].rstrip() + "…"
    return blurb


def parse_source_name(source):
    """从「《书名》作者：作者」形式的文件名解析出书名与作者。"""
    stem = Path(source).stem
    stem = _BRACKET_NOTE.sub("", stem).strip()
    author = ""
    match = _AUTHOR_LABEL.search(stem)
    if match:
        author = match.group(1).strip()
        stem = stem[:match.start()].strip()
    title = stem.strip("《》 ").strip()
    return title or "未知书名", author


def find_source_file(root, name):
    """在书目录的上级与常见原始目录里找源文件，用于统计全书字数。"""
    if not name:
        return None
    root = Path(root)
    candidates = [
        root.parent / name,
        root.parent / "novals" / name,
        root.parent.parent / "novals" / name,
        Path.cwd() / "novals" / name,
        Path.cwd() / name,
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


def count_chars(path):
    """按常见中文编码尝试解码，返回去空白后的字数；失败返回空。"""
    raw = Path(path).read_bytes()
    for encoding in SOURCE_ENCODINGS:
        try:
            text = raw.decode(encoding)
        except (UnicodeDecodeError, LookupError):
            continue
        sample = text[:SOURCE_SAMPLE]
        if sample and sum(1 for char in sample
                          if "\u4e00" <= char <= "\u9fff") / len(sample) > CJK_RATIO_FLOOR:
            return len(_WHITESPACE.sub("", text))
    return None
