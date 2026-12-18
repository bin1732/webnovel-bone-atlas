"""档案目录读写层：把档案按领域拆成 JSON 切片。

切片按领域拆而不按页面拆：页面共享同一份数据，按页面拆会重复存储并产生同步问题。
每个切片带条数与内容校验和，写入采用「临时目录 → 原子替换」，中途失败不会留下半份档案。
"""

from __future__ import annotations

from novel_atlas.core.runtime import book_lock

import hashlib
import json
import os
import shutil
import sys
from pathlib import Path

from novel_atlas.core.book import book_of, emit_json

STORE_SCHEMA_VERSION = 3
ATLAS_DIR = "atlas"
MANIFEST_FILE = "manifest.json"
LEGACY_DATA_FILE = "data.json"
BATCH_DIR = "out"
BATCH_PATTERN = "batch-*.json"

# 切片名 → 档案顶层键。空间域把两个字段合成一个切片。
SLICES = {
    "meta": ("meta",),
    "chapters": ("chapters",),
    "entities": ("entities",),
    "relations": ("relations",),
    "places": ("places",),
    "concepts": ("concepts",),
    "foreshadows": ("foreshadows",),
    "realms": ("realms",),
    "families": ("families",),
    "excluded": ("excluded",),
    "view_index": ("view_index",),
    "knowledge": ("knowledge",),
    "volumes": ("volumes",),
    "spatial": ("spatial_relations", "map_layout"),
}

ALL_DOMAINS = tuple(SLICES)

_LIST_SLICES = ("chapters", "entities", "relations", "places", "concepts",
                "foreshadows", "realms", "families", "excluded", "knowledge", "volumes")

# 各切片默认展示的字段：够定位、又不把整条记录灌进上下文
DEFAULT_FIELDS = {
    "meta": ("title", "author", "genre", "platform", "status", "chapters"),
    "chapters": ("ch", "title", "words", "hook"),
    "entities": ("id", "name", "type", "group", "first_ch"),
    "relations": ("s", "t", "type", "label", "first_ch"),
    "places": ("id", "name", "level", "branch", "parent", "first_ch"),
    "concepts": ("id", "kind", "name", "first_ch"),
    "foreshadows": ("id", "content", "plant_ch", "payoff_ch", "status"),
    "realms": ("id", "family", "name", "rank", "stages", "origin", "verified"),
    "families": ("id", "name", "power_kind", "first_ch", "verified"),
    "excluded": ("name", "kind", "reason", "origin"),
    "view_index": ("order", "family_seq", "path_seq"),
    "knowledge": ("id", "name", "truth_ch"),
    "volumes": ("name", "ch_start", "ch_end"),
    "spatial": (),
}

DEFAULT_READ_LIMIT = 20


def atlas_dir(book: Path) -> Path:
    return Path(book) / ATLAS_DIR


def manifest_path(book: Path) -> Path:
    return atlas_dir(book) / MANIFEST_FILE


def canonical_json(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def content_digest(value) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def slice_value(data: dict, name: str):
    keys = SLICES[name]
    if len(keys) == 1:
        default = [] if keys[0] in _LIST_SLICES else {}
        return data.get(keys[0], default)
    return {key: data.get(key) for key in keys}


def entry_count(value) -> int:
    if isinstance(value, (list, dict)):
        return len(value)
    return 1 if value is not None else 0


def write_atlas(book: Path, data: dict) -> Path:
    """原子写出档案目录与清单。返回档案目录。"""
    with book_lock(book):
        book = Path(book)
        target = atlas_dir(book)
        staging = book / f".atlas.tmp.{os.getpid()}"
        retired = book / f".atlas.old.{os.getpid()}"
        for directory in (staging, retired):
            if directory.exists():
                shutil.rmtree(directory)
        staging.mkdir()

        entries = {}
        for name in SLICES:
            value = slice_value(data, name)
            (staging / f"{name}.json").write_text(
                json.dumps(value, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            entries[name] = {"file": f"{name}.json",
                             "count": entry_count(value),
                             "sha256": content_digest(value)}
        (staging / MANIFEST_FILE).write_text(
            json.dumps({"schema_version": STORE_SCHEMA_VERSION, "slices": entries},
                       ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        if target.exists():
            target.rename(retired)
        staging.rename(target)
        if retired.exists():
            shutil.rmtree(retired)
        return target


def load_manifest(book: Path) -> dict:
    target = manifest_path(book)
    if not target.is_file():
        raise SystemExit(f"缺少 {target}\n  先跑 merge.py --book {book} 生成 atlas 目录")
    try:
        return json.loads(target.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise SystemExit(f"{target} 不是合法 JSON：{error}")


def read_slice(book: Path, name: str):
    if name not in SLICES:
        raise SystemExit(f"未知切片 {name}；可选：{', '.join(SLICES)}")
    target = atlas_dir(book) / f"{name}.json"
    if not target.is_file():
        raise SystemExit(f"缺少 {target}\n  先跑 merge.py --book {book} 生成 atlas 目录")
    try:
        return json.loads(target.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise SystemExit(f"{target} 不是合法 JSON：{error}")


def load_atlas(book: Path, needs=()) -> dict:
    """按声明的领域加载，返回顶层键字典；未声明的领域不出现。"""
    out = {}
    for name in needs:
        value = read_slice(book, name)
        if name == "spatial":
            out.update(value if isinstance(value, dict) else {})
        else:
            out[name] = value
    return out


def batch_files(book: Path) -> list[Path]:
    """书目录下的抽取批次。批次是档案的真相源。"""
    out = Path(book) / BATCH_DIR
    return sorted(out.glob(BATCH_PATTERN)) if out.is_dir() else []


def missing_atlas_message(book: Path) -> str:
    """缺档案目录时的下一步提示。

    三种状态分开说：有批次的书该重跑合并，只有旧快照的才迁移，两者都没有的回到分章。
    """
    target = manifest_path(book)
    batches = batch_files(book)
    if batches:
        return (f"缺少 {target}\n"
                f"  这本书有 {len(batches)} 个批次但还没合并：先跑\n"
                f"  python \"<SKILL_DIR>/scripts/merge.py\" --book \"{book}\"\n"
                "  atlas/ 只由 merge.py 生成；目录里的 data.json 是上一次合并的旧快照，"
                "不要用它重建")
    if (Path(book) / LEGACY_DATA_FILE).is_file():
        return (f"这本书只有 data.json，还没有 atlas/\n"
                f"  先运行：python \"<SKILL_DIR>/scripts/slices.py\" --book \"{book}\" migrate\n"
                "  迁移会生成 atlas/ 并删除旧 data.json；之后所有命令只认 atlas。")
    return (f"缺少 {target}\n"
            f"  这本书还没有可合并的批次：先按 references/analyze.md 用 chunk.py 分章、"
            f"写 out/batch-*.json，再跑\n"
            f"  python \"<SKILL_DIR>/scripts/merge.py\" --book \"{book}\"\n"
            "  流程跑完之前不会生成页面")


def atlas_stale_reason(book: Path, slack: float = 1.0) -> str:
    """批次是否比档案新。返回空串表示不旧。"""
    target = manifest_path(book)
    batches = batch_files(book)
    if not target.is_file() or not batches:
        return ""
    try:
        newest = max(path.stat().st_mtime for path in batches)
        made = target.stat().st_mtime
    except OSError:
        return ""
    if newest <= made + slack:
        return ""
    newest_name = max(batches, key=lambda path: path.stat().st_mtime).name
    return (f"atlas 比批次旧：{newest_name} 在上一次 merge 之后又被改过\n"
            f"  先重跑 python \"<SKILL_DIR>/scripts/merge.py\" --book \"{book}\""
            "（数据要重新合并才和批次一致）")


class AtlasStore:
    """按领域懒加载的读取层：入口声明所需领域，避免整份档案进上下文。"""

    def __init__(self, book: Path, needs=()):
        self.book = Path(book)
        self.needs = tuple(needs)
        self._data = None

    @property
    def data(self) -> dict:
        if self._data is None:
            if not manifest_path(self.book).is_file():
                raise SystemExit(missing_atlas_message(self.book))
            self._data = load_atlas(self.book, self.needs)
        return self._data

    def require(self, *names) -> dict:
        """运行中发现还需要别的领域：增量加载，不重复读已加载的切片。"""
        adding = tuple(name for name in names if name not in self.needs)
        if adding:
            self.needs += adding
            self._data = None
        return self.data


def check_atlas(book: Path, data: dict | None = None) -> list[str]:
    """核对清单与切片内容；给出源数据时再比对条数。"""
    errors = []
    manifest = load_manifest(book)
    if manifest.get("schema_version") != STORE_SCHEMA_VERSION:
        errors.append(f"manifest schema_version 应为 {STORE_SCHEMA_VERSION}，"
                      f"当前 {manifest.get('schema_version')}")
    for name, info in (manifest.get("slices") or {}).items():
        target = atlas_dir(book) / info.get("file", "")
        if not target.is_file():
            errors.append(f"切片 {name} 缺少文件 {target.name}")
            continue
        try:
            value = json.loads(target.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            errors.append(f"切片 {name} 不是合法 JSON")
            continue
        if content_digest(value) != info.get("sha256"):
            errors.append(f"切片 {name} 内容与 manifest 校验和不一致")
        if entry_count(value) != info.get("count"):
            errors.append(f"切片 {name} 条数与 manifest 不一致")
        if data is not None and name in SLICES:
            expected = entry_count(slice_value(data, name))
            if expected != info.get("count"):
                errors.append(f"切片 {name} 与 data.json 条数不一致")
    return errors


# ---- 入口执行体 ------------------------------------------------------------


def _as_items(value):
    if isinstance(value, dict):
        return list(value.values()) if value else []
    return value if isinstance(value, list) else [value]


def _filter_items(items, args):
    ids = {part.strip() for part in (args.ids or "").split(",") if part.strip()}
    names = {part.strip() for part in (args.names or "").split(",") if part.strip()}
    low = high = None
    if args.range:
        try:
            left, right = args.range.split("-", 1)
            low, high = int(left), int(right)
        except (ValueError, TypeError):
            raise SystemExit(f"--range 写法应为 1-50，当前 {args.range!r}")

    def keep(item):
        if not isinstance(item, dict):
            return not (ids or names or low is not None)
        if ids and not ({str(item.get("id")), str(item.get("ch"))} & ids):
            return False
        if names and str(item.get("name") or "") not in names:
            return False
        if low is not None:
            chapter = item.get("first_ch")
            if chapter is None:
                chapter = item.get("plant_ch", item.get("ch"))
            if not isinstance(chapter, int) or chapter < low or chapter > high:
                return False
        return True

    return [item for item in items if keep(item)]


def _project_fields(item, fields):
    if not isinstance(item, dict):
        return item
    return {key: item[key] for key in fields if key in item}


def _run_list(book: Path, as_json: bool) -> int:
    manifest = load_manifest(book)
    entries = manifest.get("slices") or {}
    if as_json:
        emit_json("slices list", book, 0,
                  schema_version=manifest.get("schema_version"), slices=entries)
        return 0
    for name in sorted(entries):
        info = entries[name]
        print(f"{name:<12} {info.get('count', 0):>6}  {info.get('file', '')}")
    return 0


def _run_check(book: Path, as_json: bool) -> int:
    errors = check_atlas(book)
    legacy = Path(book) / LEGACY_DATA_FILE
    if legacy.is_file():
        errors += check_atlas(book, json.loads(legacy.read_text(encoding="utf-8")))
    code = 1 if errors else 0
    if as_json:
        emit_json("slices check", book, code, errors=errors)
        return code
    print("切片一致" if not errors else "\n".join("✗ " + error for error in errors))
    return code


def _run_migrate(book: Path, args) -> int:
    legacy = Path(book) / LEGACY_DATA_FILE
    if not legacy.is_file():
        if manifest_path(book).is_file():
            raise SystemExit(f"{legacy} 不存在；这本书已经是 atlas 形态，不需要迁移")
        raise SystemExit(f"{legacy} 不存在。\n" + missing_atlas_message(book))
    batches = batch_files(book)
    if batches and not args.force:
        newest = max(batches, key=lambda path: path.stat().st_mtime)
        raise SystemExit(
            f"这本书有 {len(batches)} 个批次（最新 {newest.name}），不能用 data.json 重建 atlas：\n"
            f"  data.json 是上一次合并的旧快照，迁移会把它当成结果，之后照样能出图\n"
            f"  按批次重建：python \"<SKILL_DIR>/scripts/merge.py\" --book \"{book}\"\n"
            "  migrate 只用于批次出现之前的老书；确要用 data.json 覆盖，加 --force")
    data = json.loads(legacy.read_text(encoding="utf-8"))
    target = write_atlas(book, data)
    if not args.keep_legacy:
        legacy.unlink()
    if args.json:
        emit_json("slices migrate", book, 0, atlas=str(target),
                  legacy_kept=bool(args.keep_legacy))
    else:
        print(f"迁移完成  {target}")
        print("data.json  " + ("保留" if args.keep_legacy else "已删除"))
    return 0


def _run_read(book: Path, args) -> int:
    value = read_slice(book, args.slice)
    items = _filter_items(_as_items(value), args)
    total = len(items)
    fields = ([part.strip() for part in (args.fields or "").split(",") if part.strip()]
              or list(DEFAULT_FIELDS[args.slice]))
    limit = args.limit if args.limit is not None else DEFAULT_READ_LIMIT
    if limit and total > limit:
        items = items[:limit]
    rows = [_project_fields(item, fields) for item in items]
    if args.json:
        emit_json("slices read", book, 0, slice=args.slice, total=total,
                  shown=len(rows), items=rows)
    else:
        for row in rows:
            print(json.dumps(row, ensure_ascii=False, separators=(",", ":")))
        if limit and total > len(rows):
            print(f"… 共 {total} 条，已显示 {len(rows)} 条（--limit 0 显示全部）",
                  file=sys.stderr)
    return 0


def run_slices(args, script: str, parser=None) -> int:
    """切片查询入口的执行体。"""
    if not getattr(args, "book", None):
        message = "--book 需要书目录，例如 --book output/某书"
        if parser is not None:
            parser.error(message)
        raise SystemExit(message)
    book = book_of(args.book)
    mode = args.command or "list"
    if mode == "list":
        return _run_list(book, args.json)
    if mode == "check":
        return _run_check(book, args.json)
    if mode == "migrate":
        return _run_migrate(book, args)
    return _run_read(book, args)
