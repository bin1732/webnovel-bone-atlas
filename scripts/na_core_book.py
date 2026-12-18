"""书目录层的公共读写：JSON 存取、书身份文件与结构化输出外壳。"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path

from novel_atlas.core.contracts import (
    STATUS_ERROR,
    STATUS_NEEDS_ATTENTION,
    STATUS_OK,
)

_MISSING = object()

META_FILE = "meta.json"
CHUNK_META_FILE = "chunk-meta.json"

# 抽取置信度的三档：只用于分流人工复核，不参与任何门禁。
# 写错枚举才是错误，标低了不是。合并同一断言时取最差一档。
CONFIDENCE_RANK = {"high": 3, "medium": 2, "low": 1}
CONFIDENCE_OF = {value: key for key, value in CONFIDENCE_RANK.items()}


def meta_file(book: Path) -> Path:
    return Path(book) / META_FILE


def read_json(path, default=_MISSING):
    """读一份 JSON。缺文件时返回 ``default``；没给 ``default`` 就报错。

    报错统一带路径与解析位置：调用方是写小说的人与上层流程，
    裸异常只会把人引向 Python 文档。

    ``default`` 用哨兵而不是 ``None``：空字典与 ``None`` 都是合法缺省值，
    用 ``None`` 当「没给」就分不出「缺文件时返回 None」和「缺文件时报错」。
    """
    target = Path(path)
    if not target.is_file():
        if default is not _MISSING:
            return default
        raise SystemExit(f"找不到文件：{target}")
    try:
        return json.loads(target.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise SystemExit(f"{target} 不是合法 JSON：{error}")


def read_meta(book: Path) -> dict:
    doc = read_json(meta_file(book), {})
    return doc if isinstance(doc, dict) else {}


def write_meta(book: Path, values: dict) -> Path:
    """合并写回书身份文件：空值不覆盖已有非空值，其余键原样保留。"""
    target = meta_file(book)
    doc = read_meta(book)
    changed = False
    for key, value in values.items():
        if value in (None, "", []):
            continue
        if doc.get(key) != value:
            doc[key] = value
            changed = True
    if changed or not target.is_file():
        doc.setdefault("schema_version", 1)
        doc["updated_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        target.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n",
                          encoding="utf-8", newline="\n")
    return target


def emit_json(command: str, book, code: int, status: str | None = None, **fields) -> None:
    """``--json`` 的统一外壳：四键固定，其余字段按脚本附加，``None`` 字段不输出。"""
    payload = {
        "ok": code == 0,
        "status": status or (STATUS_OK if code == 0 else
                             (STATUS_NEEDS_ATTENTION if code == 1 else STATUS_ERROR)),
        "command": command,
        "book": str(book),
    }
    payload.update({key: value for key, value in fields.items() if value is not None})
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def _nearest_book_dir(file: Path) -> Path:
    """从误传的文件往上找真正的那一层书目录。

    常见的误传是 ``<书>/data.json``、``<书>/atlas/places.json`` 或
    ``<书>/chapters/ch-0001.txt``——后两者的父目录只是数据目录，
    照它跑下一步只会得到更深的死胡同。所以按「最近的、含档案迹象的祖先」提示。
    """
    for candidate in [file.parent, *file.parent.parents]:
        if ((candidate / "atlas" / "manifest.json").is_file()
                or (candidate / "data.json").is_file()
                or (candidate / "chapters").is_dir()):
            return candidate
    return file.parent


def book_of(value) -> Path:
    """把 ``--book`` 解析成存在的书目录。

    相对路径按当前工作目录解析，这是最容易踩的坑：一旦当前目录不在项目根，
    所有命令都会报「找不到书目录」，报错里不提当前目录的话要猜好几轮。
    所以这里把当前目录、同级的其他书、以及绝对路径写法一起给出来。
    """
    path = Path(value).expanduser()
    if path.is_file():
        raise SystemExit(f"--book 要传书目录，不是文件：{path}\n"
                         f"  正确写法：--book {_nearest_book_dir(path)}")
    if not path.is_dir():
        cwd = Path.cwd()
        lines = [f"找不到书目录 {path}",
                 f"  当前目录 {cwd}（--book 的相对路径按它解析）"]
        parent = path.parent if str(path.parent) not in ("", ".") else cwd
        if parent.is_dir():
            # 书的识别放宽到 chapters/：刚分完章、还没合并的书也该列出来
            peers = sorted(item.name for item in parent.iterdir()
                           if item.is_dir()
                           and ((item / "atlas" / "manifest.json").is_file()
                                or (item / "chapters").is_dir()))
            if peers:
                shown = "、".join(peers[:8]) + ("…" if len(peers) > 8 else "")
                lines.append(f"  {parent} 下有这些书：{shown}")
        lines.append(f"  绝对路径写法：--book {path if path.is_absolute() else cwd / path}")
        raise SystemExit("\n".join(lines))
    return path.resolve()


def chapter_files(path) -> list[tuple[int, Path]]:
    """按章号排序的 ``(章号, 文件)``。

    ``path`` 可以是书目录，也可以是 ``chapters/`` 本身。
    章号从文件名取而不按排序位置：补章后 ``ch-0010`` 会排在 ``ch-0002`` 前面。
    目录不存在时返回空列表，由调用方决定是报错还是当空书。
    """
    directory = Path(path)
    if directory.name != "chapters" and (directory / "chapters").is_dir():
        directory = directory / "chapters"
    found = []
    for item in directory.glob("ch-*.txt"):
        match = re.search(r"ch-(\d+)", item.name)
        if match:
            found.append((int(match.group(1)), item))
    return sorted(found)


def read_chapters(path, up_to=None) -> list[tuple[int, str]]:
    """按章号升序读出 ``(章号, 原文)``。``up_to`` 只收章号不超过它的章节。

    读原文时对坏字节做替换：本地编码千奇百怪，半个坏字节不该让整本书读不出来。
    """
    out = []
    for number, item in chapter_files(path):
        if up_to is not None and number > up_to:
            continue
        out.append((number, item.read_text(encoding="utf-8", errors="replace")))
    return out


def chunk_meta(book: Path):
    """分章元信息文件；不存在时返回 ``None``（校验时是可选项）。"""
    target = Path(book) / CHUNK_META_FILE
    return target if target.is_file() else None


def batch_file(book: Path, value: str) -> Path:
    """``--batch`` 既接受批次名，也接受现成路径。"""
    candidate = Path(value)
    if candidate.is_file():
        return candidate
    name = value if candidate.suffix == ".json" else f"{value}.json"
    target = Path(book) / "out" / name
    if not target.is_file():
        raise SystemExit(f"找不到批次 {value}：既不是现成文件，也不在 {Path(book) / 'out'}")
    return target


def anomalies_file(book: Path, must: bool = False) -> Path:
    """疑点索引文件；``must`` 为真时缺文件直接报错。"""
    target = Path(book) / "anomalies.json"
    if must and not target.is_file():
        raise SystemExit(f"缺少 {target}\n  先跑 anomalies.py --book {book}")
    return target


def out_path(book: Path, value, default: str) -> Path:
    """``--out`` 只表示产物目录：给了就用，没给就用书目录下的默认位置。"""
    return Path(value) if value else Path(book) / default


# 书身份字段：命令行 > meta.json > 默认
PROFILE_FIELDS = ("title", "author", "genre", "platform", "status")
PROFILE_DEFAULTS = {"genre": "未标注", "status": "完结"}


def resolve_profile(book: Path, overrides: dict) -> tuple[dict, dict]:
    """按「命令行 > 书身份文件 > 默认」求出书身份。

    返回 ``(最终值, 来源)``：来源记录每项来自命令行、身份文件还是默认，
    供入口打印「这次用的是哪来的」。
    """
    meta = read_meta(book)
    # 书名等于源文件名时视为「没填」：那是切章从文件名抄来的默认值。
    # 文件名常是处理后的代号，真正的书名在书名页。
    source_file = str(meta.get("source_file") or "").strip()
    if source_file and meta.get("title") and meta["title"] == Path(source_file).stem:
        meta = {**meta, "title": ""}
    values, origins = {}, {}
    for key in PROFILE_FIELDS:
        raw = overrides.get(key) or ""
        if raw:
            values[key], origins[key] = raw, "cli"
        elif meta.get(key):
            values[key], origins[key] = meta[key], "meta"
        else:
            values[key], origins[key] = PROFILE_DEFAULTS.get(key, ""), "default"
    return values, origins
