"""读取原文：编码探测、纯文本与电子书解析、行规范化。"""

from __future__ import annotations

import re
import zipfile
from html import unescape
from pathlib import Path

# 编码候选，按尝试顺序排列
ENCODING_CANDIDATES = ("utf-8-sig", "utf-8", "gb18030", "gbk", "big5", "utf-16")
# UTF-8 快路径：合法 UTF-8 直接采用，避免纯英文被 utf-16 解成一串「看起来像汉字」的字节
UTF8_FAST_PATH = ("utf-8-sig", "utf-8")
# 抽样长度
SAMPLE_SIZE = 8000
# 可打印字符占比下限
PRINTABLE_RATIO = 0.95

# 高频汉字：给「同一串字节按不同编码解出来」的候选打分。
# 繁体文本按简体编码也能解出来，但会解成生僻字，高频字命中率明显低于正确编码。
FREQUENT_CHARS = frozenset(
    "的一是不了人我在有他这为之大来以个中上们到说国和地也子时道出而要于就下得可你年生"
    "自会那后能对着事其里所去行过家十用发天如然作方成者多日都三小军二无同么经法当起与"
    "好看学进种将还分此心前面又定见只主没公从而第章回卷他说走想知见叫坐起身手头眼睛"
)

_MARKDOWN_HEADING = re.compile(r"^\s{0,3}#{1,6}[ \t]*")

# 电子书正文按块级标签断行，其余标签直接删；不引入 HTML 解析依赖
_BLOCK_TAG = re.compile(
    r"</?(?:p|div|br|h[1-6]|li|tr|section|article|blockquote)\b[^>]*>", re.I)
_DISCARD_BLOCK = re.compile(r"<(script|style)\b[^>]*>.*?</\1>", re.I | re.S)
_ANY_TAG = re.compile(r"<[^>]+>")

_OPF_ITEM = re.compile(r'<item\b[^>]*\bid=["\']([^"\']+)["\'][^>]*\bhref=["\']([^"\']+)["\']')
_OPF_ITEM_HREF = re.compile(r'<item\b[^>]*\bhref=["\']([^"\']+)["\']')
_OPF_ITEMREF = re.compile(r'<itemref\b[^>]*\bidref=["\']([^"\']+)["\']')


def _spine_order(archive):
    """按内容文档的阅读顺序返回正文文件；解析不出来返回 ``None`` 由调用方兜底。

    必须按阅读顺序而不是文件名排序：内部文件常叫 c01.xhtml / c02.xhtml，
    也有 split_000.html 这种，按名字排会把章节顺序打乱。
    """
    packages = [name for name in archive.namelist() if name.lower().endswith(".opf")]
    if not packages:
        return None
    base = Path(packages[0]).parent.as_posix()
    try:
        package = archive.read(packages[0]).decode("utf-8", "replace")
    except Exception:  # noqa: BLE001
        return None
    items = dict(_OPF_ITEM.findall(package))
    if not items:
        items = {match.group(1): match.group(1) for match in _OPF_ITEM_HREF.finditer(package)}
    references = _OPF_ITEMREF.findall(package)
    names = set(archive.namelist())
    ordered = []
    for ref in references:
        href = items.get(ref)
        if not href:
            continue
        full = href if base in ("", ".") else f"{base}/{href}"
        if full in names:
            ordered.append(full)
    return ordered or None


def read_ebook(path):
    """把电子书的正文按阅读顺序拼成纯文本。"""
    source = Path(path)
    try:
        archive = zipfile.ZipFile(source)
    except zipfile.BadZipFile:
        raise SystemExit(
            f"{source.name} 不是有效的电子书（压缩包解压失败）。"
            "若是加密文件，请先解密，或转成纯文本。")

    if any(name.lower() == "meta-inf/encryption.xml" for name in archive.namelist()):
        raise SystemExit(f"{source.name} 带加密保护，读不了。请先解密，或转成纯文本。")

    order = _spine_order(archive) or sorted(
        name for name in archive.namelist()
        if name.lower().endswith((".xhtml", ".html", ".htm")))
    parts = []
    for name in order:
        raw = archive.read(name).decode("utf-8", "replace")
        # 文档头里的标题会被当成正文的一行、抢走正文的真标题，整块丢掉再抽正文
        raw = re.sub(r"<head\b[^>]*>.*?</head>", " ", raw, flags=re.I | re.S)
        body = _DISCARD_BLOCK.sub(" ", raw)
        body = _BLOCK_TAG.sub("\n", body)      # 块级标签换成换行，保住段落边界
        body = _ANY_TAG.sub("", body)          # 其余标签直接删
        body = unescape(body)
        body = "\n".join(line.strip() for line in body.splitlines())
        if body.strip():
            parts.append(body)
    if not parts:
        raise SystemExit(f"{source.name} 里没找到正文（文档全为空）")
    return "\n\n".join(parts), "epub"


def _readable(text):
    """UTF-8 快路径的可用性判断：抽样非空、无空字节、可打印占比达标。"""
    sample = text[:SAMPLE_SIZE]
    if not sample or "\x00" in sample:
        return False
    printable = sum(1 for char in sample
                    if char.isprintable() or char in "\n\r\t") / len(sample)
    return printable >= PRINTABLE_RATIO


def read_text(path):
    """读原文并给出所用编码。"""
    if Path(path).suffix.lower() == ".epub":
        return read_ebook(path)

    raw = Path(path).read_bytes()
    for encoding in UTF8_FAST_PATH:
        try:
            text = raw.decode(encoding)
        except (UnicodeDecodeError, LookupError):
            continue
        if _readable(text):
            return text, encoding

    best = None
    for encoding in ENCODING_CANDIDATES:
        try:
            text = raw.decode(encoding)
        except (UnicodeDecodeError, LookupError):
            continue
        sample = text[:SAMPLE_SIZE]
        if not sample:
            continue
        # 用高频汉字命中率给候选打分
        score = sum(1 for char in sample if char in FREQUENT_CHARS) / len(sample)
        if best is None or score > best[0]:
            best = (score, text, encoding)
    if best:
        return best[1], best[2]
    raise SystemExit("无法识别文件编码")


def load_lines(src):
    """读原文并规范化成行：统一换行，剥掉行首的 Markdown 标题标记。"""
    text, encoding = read_text(src)
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    return [_MARKDOWN_HEADING.sub("", line) for line in normalized.split("\n")], encoding
