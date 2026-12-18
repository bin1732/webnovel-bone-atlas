"""名称归一化、泛称过滤和粗粒度相似度。"""

from __future__ import annotations

import hashlib
import re

# 这些别名指向的是「身份」而不是「某个人」，参与归并会误伤
GENERIC_ALIASES = {
    "师兄", "师姐", "师弟", "师妹", "师父", "师傅", "师叔", "师伯",
    "长老", "前辈", "道友", "老祖", "大人", "公子", "姑娘", "小姐",
    "掌门", "宗主", "陛下", "殿下", "阁下", "兄台", "老大",
}

# 序数称谓指向位份而非具体人；颜色加衣着只是当场的视觉描述，跨批次极易撞车
GENERIC_ALIAS_RE = re.compile(
    r"^[一二三四五六七八九十]+(夫人|太太|奶奶|娘|姨|小姐|公子|少爷|爷)$"
    r"|^(蓝|白|青|灰|黑|黄|绿|红)衣(人|青年|老者|少女|女子|汉子)$")

# 姓氏加氏重名极多，不能只凭名字跨阵营合并
GENERIC_NAME_RE = re.compile(r"^[\u4e00-\u9fa5]{1,2}氏$")

# 体格、年龄、外貌称谓本身不含身份信息；组织职务不指向具体的人；
# 泛称称呼与自称代词同样不指向具体的人
GENERIC_ALIAS_EXTRA = {
    "大汉", "巨汉", "恶汉", "壮汉", "汉子", "胖子", "瘦子", "矮子",
    "老者", "老翁", "老道", "老头", "青年人", "青年", "男子", "女子",
    "少女", "少妇", "妇人", "老人", "中年人", "中年男子", "中年妇人",
    "修士", "道人", "道士", "儒生", "书生", "和尚",
    "黑汉", "精壮汉子", "魁梧汉子", "虬须大汉",
    "光头大汉", "络腮胡子大汉", "白面书生", "白须老者", "白发老者",
    "大长老", "太上长老", "门主", "教主", "族长", "家主", "堂主",
    "阁主", "岛主", "城主", "国主", "圣主", "护法",
    "老怪物", "老家伙", "老东西", "老鬼", "老怪",
    "小家伙", "小丫头", "小娃", "小子", "此子", "此女", "此人",
    "本侯", "本座", "本尊", "本宫", "老夫", "贫道", "在下", "晚辈",
    "妾身", "小女子", "侍妾", "道侣",
}

# 「外貌或衣着修饰 + 人称」的复合写法
_APPEARANCE = (r"(大|小|胖|瘦|高|矮|壮|精壮|魁梧|虬须|虬髯|络腮|络腮胡|秃|秃眉|光头"
               r"|披发|白发|白须|银发|灰发|锦袍|黑袍|白袍|青衫|蓝衫|灰衣|黄衫|皂袍"
               r"|黑衫|儒衫|冷艳|妖艳|艳丽|娇媚|妩媚|美艳|绝美|秀美|清秀|清丽|俏丽"
               r"|貌美|蒙面|蒙脸|面纱|干瘦|枯瘦|白净)")
_ROLE = (r"(汉|汉子|大汉|巨汉|老者|老翁|老道|青年|男子|女子|少女|少妇|妇人|人|子"
         r"|修士|女修|男修|道人|道士|儒生|师叔|师伯|师兄|师弟|师姐|师妹"
         r"|中年人|中年男子|中年妇人)")
GENERIC_ALIAS_EXTRA_RE = re.compile(rf"^{_APPEARANCE}+{_ROLE}$|^(老|小|胖|瘦){_ROLE}$")

# 「姓氏或氏 + 外貌身份」
GENERIC_DESCRIPTOR_RE = re.compile(
    r"^[\u4e00-\u9fa5]{1,2}(姓|氏)[\u4e00-\u9fa5]{0,3}"
    r"(老者|青年|中年人|中年男子|中年妇人|男子|女子|少女|少妇|妇人"
    r"|修士|女修|男修|大汉|汉子|道人|儒生|人)?$")

_NAME_PUNCT = re.compile(r"[·・．.、，,（）()\[\]【】]")


def norm(value):
    """归一化名字用于匹配：去空格、去标点。"""
    value = (value or "").strip()
    value = value.replace("　", "").replace(" ", "")
    return _NAME_PUNCT.sub("", value)


def is_generic_alias(alias):
    """该名字是否有资格参与「别名 → 实体」的归并。

    泛称、序数称谓、颜色加衣着、姓氏加氏、姓氏加外貌身份、体格与外貌称谓都不算：
    它们指向身份或当场外观，跨批次极易撞车。合并与检测共用这一处判定。
    """
    normalized = norm(alias)
    if not normalized or len(normalized) < 2:
        return True
    return (normalized in GENERIC_ALIASES or normalized in GENERIC_ALIAS_EXTRA
            or bool(GENERIC_ALIAS_RE.match(normalized))
            or bool(GENERIC_ALIAS_EXTRA_RE.match(normalized))
            or bool(GENERIC_DESCRIPTOR_RE.match(normalized))
            or bool(GENERIC_NAME_RE.match(normalized)))


def alias_name_conflicts(records, name_index=None):
    """找出「某实体的别名恰好是另一个实体的正名」的情况。

    这类别名不是昵称，而是另一个人。直接据此合并会把两个人并成一条，
    所以只做检测，由人工合并白名单决定是否真的算同一人。
    """
    recs = list(records)
    if name_index is None:
        name_index = {}
        for record in recs:
            name = norm(record.get("name"))
            if name:
                name_index.setdefault(name, record.get("id"))
    out, seen = [], set()
    for record in recs:
        own = norm(record.get("name"))
        for alias in record.get("aliases") or []:
            normalized = norm(alias)
            if not normalized or normalized == own or is_generic_alias(normalized):
                continue
            target = name_index.get(normalized)
            if not target or target == record.get("id"):
                continue
            key = (record.get("id"), normalized, target)
            if key in seen:
                continue
            seen.add(key)
            out.append({
                "alias": normalized,
                "owner_id": record.get("id"),
                "owner_name": record.get("name"),
                "target_id": target,
                "target_name": next((item.get("name") for item in recs
                                     if item.get("id") == target), normalized),
            })
    return out


def sim(left, right):
    """粗粒度相似度：完全包含或二元组重合度。"""
    left, right = norm(left), norm(right)
    if not left or not right:
        return 0.0
    if left == right:
        return 1.0
    if len(left) >= 2 and len(right) >= 2 and (left in right or right in left):
        return 0.75
    left_grams = {left[i:i + 2] for i in range(len(left) - 1)}
    right_grams = {right[i:i + 2] for i in range(len(right) - 1)}
    if not left_grams or not right_grams:
        return 0.0
    return len(left_grams & right_grams) / len(left_grams | right_grams)


def entity_id(name, type_="character"):
    """新实体的确定性标识：由名字加类型派生。

    不用随机值：同一本书重跑、换机器、隔一年再合并，都必须得到同一个标识，
    否则批次差异全红、页面锚点失效、合并记录无法互证。真撞了由合并阶段加后缀兜底。

    只用于**缺标识**的新实体；手写的可读标识一律保留。
    """
    key = f"{norm(name)}|{type_ or 'character'}"
    return "e_" + hashlib.sha1(key.encode("utf-8")).hexdigest()[:8]
