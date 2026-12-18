"""运行期保障：编码统一、结构化错误与进程内互斥。

三项能力全部以「不改默认行为」为前提：

- **编码统一**：把标准输出与错误输出固定为 UTF-8，避免不同系统默认编码造成中文乱码。
- **结构化错误**：只有显式传入 ``--json-errors`` 时才生效，把原本直接输出的终止消息
  改成机器可读的 JSON；未传该开关时，错误文案与退出码保持原样。
- **进程互斥**：同一本书的写入操作串行化，避免两个进程同时改写造成档案损坏。
  锁文件放在系统临时目录，不进入书目录，结束后立即移除。
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import sys
import tempfile
from pathlib import Path
from typing import Callable

JSON_ERRORS_FLAG = "--json-errors"


def ensure_utf8_io() -> None:
    """把标准流固定为 UTF-8；不支持重配置的运行环境保持原样。"""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8")
        except (ValueError, OSError):
            pass


def _book_from_argv(argv: list[str]) -> str | None:
    """从命令行里取出书目录；没有就留空，让外壳省略该字段。"""
    for index, token in enumerate(argv):
        if token.startswith("--book="):
            return token.split("=", 1)[1]
        if token in ("--book", "--book-a", "--project-root") and index + 1 < len(argv):
            candidate = argv[index + 1]
            if candidate.startswith("-"):
                continue
            return candidate
    return None


def emit_error_envelope(script: str, argv: list[str], code: int, message: str) -> None:
    """按统一外壳输出结构化终止信息。"""
    body = {
        "ok": code == 0,
        "status": "ok" if code == 0 else "error",
        "command": script,
        "book": _book_from_argv(argv),
        "error": {"code": code, "message": message},
    }
    sys.stdout.write(json.dumps(body, ensure_ascii=False, indent=2) + "\n")


def run_entry(main: Callable[[], int], script: str) -> int:
    """入口统一包装：先固定编码，再按需接管终止消息。"""
    ensure_utf8_io()
    argv = list(sys.argv[1:])
    structured = JSON_ERRORS_FLAG in argv
    if structured:
        argv = [token for token in argv if token != JSON_ERRORS_FLAG]
        sys.argv = [sys.argv[0], *argv]

    try:
        result = main()
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else 1
        if not structured:
            raise
        emit_error_envelope(script, argv, code, "" if isinstance(exc.code, int) else str(exc.code))
        return code
    return result if isinstance(result, int) else 0


def _lock_path(book: Path) -> Path:
    """锁文件路径：书目录绝对路径的摘要，落在系统临时目录。"""
    digest = hashlib.sha256(str(Path(book).resolve()).encode("utf-8")).hexdigest()[:24]
    return Path(tempfile.gettempdir()) / f"novel-atlas-{digest}.lock"


@contextlib.contextmanager
def book_lock(book: Path):
    """同一本书的写入互斥。锁文件只做句柄占用，退出即删除。"""
    path = _lock_path(book)
    handle = None
    try:
        handle = open(path, "a+")
        try:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        except ImportError:
            try:
                import msvcrt
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
            except (ImportError, OSError):
                pass
        except OSError:
            pass
        yield
    finally:
        if handle is not None:
            try:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            except Exception:
                try:
                    import msvcrt
                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                except Exception:
                    pass
            handle.close()
        with contextlib.suppress(OSError):
            path.unlink()
