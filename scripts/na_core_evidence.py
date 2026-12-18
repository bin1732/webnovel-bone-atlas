"""证据坐标与引文的共享校验。

档案校验与批次校验都要判断「这条证据能不能落到原文」，两边共用同一实现，
批次阶段就能拦住，规则不会漂移。

判定口径：

- 语法与结构类问题（坐标写法、章号越界、引文空、超长、含换行、证据缺失）是错误；
- 「坐标指到不存在的段落」是错误：溯源点不存在，不是风格问题；
- 「引文指到了别的段」同样是错误：章节里能找到这句话，但坐标不是它的位置，
  比越界更隐蔽——读者点溯源会跳到无关段落；
- 只有「引文在本章里完全找不到」保留警告：重新分章、文本版本差异都会造成这种情况，
  需要人判断是改坐标还是改文本。

全部依赖章节原文；没有原文时这些检查自动跳过。
"""

from __future__ import annotations

import re
from pathlib import Path

COORD_RE = re.compile(r"ch(\d+)(?::p(\d+))?")
RULE = "证据"

MAX_QUOTE_CHARS = 120
CHAPTER_FILE_FORMAT = "ch-{number:04d}.txt"
_WHITESPACE = re.compile(r"\s+")


class EvidenceChecker:
    def __init__(self, report, *, chapters_total=None, chapters_dir=None):
        self.report = report
        self.chapters_total = chapters_total
        self.chapters_dir = Path(chapters_dir) if chapters_dir else None
        self._paragraph_counts = {}
        self._texts = {}
        self._lines = {}

    def chapter_file(self, chapter):
        if self.chapters_dir is None:
            return None
        return self.chapters_dir / CHAPTER_FILE_FORMAT.format(number=chapter)

    def chapter_paragraphs(self, chapter):
        if self.chapters_dir is None:
            return None
        if chapter not in self._paragraph_counts:
            target = self.chapter_file(chapter)
            self._paragraph_counts[chapter] = (
                len(self.chapter_lines(chapter)) if target.exists() else None)
        return self._paragraph_counts[chapter]

    def chapter_lines(self, chapter):
        """按非空行切段，与原文检索同一口径，供段落定位复用。"""
        if self.chapters_dir is None:
            return []
        if chapter not in self._lines:
            target = self.chapter_file(chapter)
            self._lines[chapter] = (
                [line.strip() for line in target.read_text(
                    encoding="utf-8", errors="replace").splitlines() if line.strip()]
                if target.exists() else [])
        return self._lines[chapter]

    def chapter_text(self, chapter):
        if self.chapters_dir is None:
            return None
        if chapter not in self._texts:
            target = self.chapter_file(chapter)
            self._texts[chapter] = (target.read_text(encoding="utf-8", errors="replace")
                                    if target.exists() else None)
        return self._texts[chapter]

    def check_coord(self, where, raw):
        match = COORD_RE.fullmatch(str(raw))
        if not match:
            self.report.err(RULE, f"{where} 的坐标 {raw!r} 不是 chN / chN:pM",
                            "evidence_coord_format")
            return None
        chapter = int(match.group(1))
        if self.chapters_total is not None \
                and not 1 <= chapter <= self.chapters_total:
            self.report.err(RULE, f"{where} 的章号 ch{chapter} 超出 1..{self.chapters_total}",
                            "evidence_ch_out_of_range")
            return None
        paragraph = int(match.group(2)) if match.group(2) else None
        if paragraph is not None:
            count = self.chapter_paragraphs(chapter)
            if count is not None and paragraph > count:
                self.report.err(RULE,
                                f"{where} 的坐标 ch{chapter}:p{paragraph} 越界"
                                f"（该章只有 {count} 段）",
                                "evidence_para_out_of_range")
        return chapter, paragraph

    def check_quote_para(self, where, chapter, paragraph, quote):
        """引文必须落在坐标指向的那一段。

        只比「整章包含」不够：坐标写到别的段时，全章搜索照样命中。
        这里额外定位实际段号，指错就报错误（越界已报过，不重复）。
        """
        if paragraph is None:
            return
        paragraphs = self.chapter_lines(chapter)
        if not paragraphs or paragraph > len(paragraphs):
            return
        compact = _WHITESPACE.sub("", quote)
        if not compact:
            return
        if compact in _WHITESPACE.sub("", paragraphs[paragraph - 1]):
            return
        # 相邻两段能拼出引文的，多半是原文硬换行被切成两段：提示而非判错
        for left, right in ((paragraph - 1, paragraph), (paragraph, paragraph + 1)):
            if left < 1 or right > len(paragraphs):
                continue
            joined = _WHITESPACE.sub("", paragraphs[left - 1] + paragraphs[right - 1])
            if compact in joined:
                self.report.warn(
                    RULE,
                    f"{where} 的 quote 跨了 ch{chapter}:p{left} 与 p{right} 两段；"
                    "确认段落切分后再改坐标", "evidence_quote_spans_para")
                return
        found = next((index + 1 for index, text in enumerate(paragraphs)
                      if compact in _WHITESPACE.sub("", text)), None)
        if found is None:
            return  # 全章找不到：由「引文未命中」统一报，不叠加
        if found == paragraph:
            return
        self.report.err(
            RULE,
            f"{where} 的坐标 ch{chapter}:p{paragraph} 指错段落：quote 实际在第 {found} 段",
            "evidence_para_mismatch")

    def check_evidence(self, where, raw):
        """校验一条证据对象；返回 ``(章号, 段号)`` 或 ``None``。"""
        if not isinstance(raw, dict):
            self.report.err(RULE, f"{where} 必须是 {{coordinate, quote}} 对象",
                            "evidence_not_object")
            return None
        extra = sorted(set(raw) - {"coordinate", "quote"})
        if extra:
            self.report.err(RULE, f"{where} 含多余字段 {extra}；只允许 coordinate / quote",
                            "evidence_extra_keys")
        got = self.check_coord(where, raw.get("coordinate"))
        if got is None:
            return None
        quote = raw.get("quote")
        if not isinstance(quote, str) or not quote.strip():
            self.report.err(RULE, f"{where} 的 quote 为空", "evidence_quote_empty")
            return got
        if len(quote) > MAX_QUOTE_CHARS:
            self.report.err(RULE, f"{where} 的 quote 超过 {MAX_QUOTE_CHARS} 字",
                            "evidence_quote_too_long")
        if "\n" in quote or "\r" in quote:
            self.report.err(RULE, f"{where} 的 quote 含换行", "evidence_quote_newline")
        text = self.chapter_text(got[0])
        if text is not None and _WHITESPACE.sub("", quote) not in _WHITESPACE.sub("", text):
            self.report.warn(RULE, f"{where} 的 quote 在第 {got[0]} 章原文中找不到",
                             "evidence_quote_not_found")
        else:
            self.check_quote_para(where, got[0], got[1], quote)
        return got

    def check(self, data):
        """校验关系与伏笔的证据；``data`` 可以是整份档案，也可以是单个批次。"""
        for relation in data.get("relations") or []:
            tag = f"{relation.get('s')}→{relation.get('t')}"
            evidence = relation.get("evidence")
            if not isinstance(evidence, list):
                self.report.err(RULE, f"关系 {tag} 的 evidence 必须是「坐标+原文」数组",
                                "evidence_not_array")
                continue
            if not evidence:
                self.report.err(RULE, f"关系 {tag} 的 evidence 为空；每条关系都要给原文证据",
                                "evidence_empty")
                continue
            for index, item in enumerate(evidence):
                self.check_evidence(f"关系 {tag} 的 evidence[{index}]", item)

        for foreshadow in data.get("foreshadows") or []:
            for key, chapter_key in (("plant_evidence", "plant_ch"),
                                     ("payoff_evidence", "payoff_ch")):
                raw = foreshadow.get(key)
                if raw is None:
                    continue
                got = self.check_evidence(f"伏笔 {foreshadow.get('id')} 的 {key}", raw)
                if got is None:
                    continue
                declared = foreshadow.get(chapter_key)
                if isinstance(declared, int) and declared != got[0]:
                    self.report.warn(RULE,
                                     f"伏笔 {foreshadow.get('id')} 的 {key} 指向 ch{got[0]}，"
                                     f"但 {chapter_key}={declared}",
                                     "evidence_ch_mismatch")
