"""入口脚本的公共部件：结构化输出外壳、通用开关与书目录解析。

``--json`` 契约：stdout 只有一个 JSON 对象，外壳四键固定为
``ok`` / ``status`` / ``command`` / ``book``，其余字段按脚本附加。
人读进度一律走 stderr。退出码语义：0 通过、1 需要人工处理、2 参数错。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from novel_atlas.core.contracts import (
    EXIT_ATTENTION,
    EXIT_OK,
    STATUS_NEEDS_ATTENTION,
    STATUS_OK,
)

JSON_FLAG_HELP = "以 JSON 输出结构化结果（字段见 SKILL.md「--json 契约」）"
SEEK_JSON_FLAG_HELP = "以 JSON 输出，便于程序读取"
BOOK_FLAG_HELP = "书目录（含 atlas/ / chapters/ / out/）"


def add_json_flag(parser, help_text: str = JSON_FLAG_HELP) -> None:
    parser.add_argument("--json", action="store_true", help=help_text)


def add_book_flag(parser, help_text: str = BOOK_FLAG_HELP, required: bool = False) -> None:
    parser.add_argument("--book", required=required, metavar="DIR", help=help_text)


def add_hidden_book(parser) -> None:
    """子命令上的 ``--book``：写在子命令之后也能用，且不覆盖顶层已解析的值。

    默认值用 ``SUPPRESS`` 而不是 ``None``——子命令的默认值会盖掉主解析器
    已经设好的值，写成 ``None`` 会让 ``--book X scan`` 里的 X 凭空消失。
    """
    parser.add_argument("--book", default=argparse.SUPPRESS, metavar="DIR",
                        help=argparse.SUPPRESS)


def add_hidden_json(parser) -> None:
    """子命令上的 ``--json``：同样的 ``SUPPRESS`` 口径。"""
    parser.add_argument("--json", action="store_true", default=argparse.SUPPRESS,
                        help=argparse.SUPPRESS)


def resolve_book(raw: str) -> Path:
    """把 ``--book`` 解析为绝对路径；相对路径按当前工作目录解析。"""
    book = Path(raw)
    if not book.is_absolute():
        book = Path.cwd() / book
    return book


def command_name(script: str, subcommand: str | None = None) -> str:
    return f"{script} {subcommand}" if subcommand else script


def envelope(command: str, book: Path | None, status: str, **payload) -> dict:
    ok = status == STATUS_OK
    body = {
        "ok": ok,
        "status": status,
        "command": command,
        "book": str(book) if book is not None else None,
    }
    body.update(payload)
    return body


def emit_json(body: dict) -> None:
    sys.stdout.write(json.dumps(body, ensure_ascii=False, indent=2) + "\n")


def status_for(ok: bool) -> str:
    return STATUS_OK if ok else STATUS_NEEDS_ATTENTION


def exit_code_for(ok: bool) -> int:
    return EXIT_OK if ok else EXIT_ATTENTION


def note(message: str) -> None:
    """人读进度：只写 stderr，不污染结构化 stdout。"""
    sys.stderr.write(message + "\n")
