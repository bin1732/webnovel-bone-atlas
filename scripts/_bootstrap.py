"""运行时装载器：让入口脚本在「源码树」与「扁平分发包」两种形态下都能导入核心包。

本产品对外只暴露入口脚本，核心实现收在 ``novel_atlas`` 包里。发布形态受目录
层级限制，核心模块需要平铺在 ``scripts`` 下，此时由本模块安装一个导入映射器，
把包路径还原到同目录的平铺文件：

===========================  ==========================
包路径                        平铺文件
===========================  ==========================
``novel_atlas``               ``na_pkg_root.py``
``novel_atlas.core``          ``na_pkg_core.py``
``novel_atlas.core.store``    ``na_core_store.py``
===========================  ==========================

包与普通模块必须严格区分：只有包才允许继续下钻，也只有包才带搜索路径。
若把普通模块误标成包，其内部的相对导入会整体下移一层，导入到错误的名字，
使被引用对象静默变成空模块。

源码树形态下 ``scripts`` 下没有包根文件，本模块不安装任何东西，导入行为保持原样。
"""

from __future__ import annotations

import importlib.abc
import importlib.util
import sys
from pathlib import Path

PACKAGE = "novel_atlas"
FLAT_PREFIX = "na_"
FLAT_PACKAGE_PREFIX = "na_pkg_"
ROOT_MODULE = "root"


def _flat_name(dotted: str) -> str:
    """把包内相对路径折成平铺文件名主干。"""
    return ROOT_MODULE if not dotted else dotted.replace(".", "_")


class FlatModuleResolver(importlib.abc.MetaPathFinder):
    """把 ``novel_atlas.*`` 解析到同目录下的平铺模块文件。"""

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def find_spec(self, fullname, path=None, target=None):
        if fullname != PACKAGE and not fullname.startswith(PACKAGE + "."):
            return None
        dotted = fullname[len(PACKAGE):].strip(".")
        stem = _flat_name(dotted)
        module_file = self._directory / f"{FLAT_PREFIX}{stem}.py"
        if module_file.exists():
            return importlib.util.spec_from_file_location(fullname, module_file)
        package_file = self._directory / f"{FLAT_PACKAGE_PREFIX}{stem}.py"
        if package_file.exists():
            return importlib.util.spec_from_file_location(
                fullname, package_file, submodule_search_locations=[])
        # 映射不到就交回默认机制报错。不得伪造空包，
        # 否则拼写错误会静默变成一个空模块。
        return None


def _already_installed() -> bool:
    return any(isinstance(finder, FlatModuleResolver) for finder in sys.meta_path)


def _package_importable() -> bool:
    try:
        return importlib.util.find_spec(PACKAGE) is not None
    except (ImportError, ValueError):
        return False


def install() -> None:
    directory = Path(__file__).resolve().parent
    if not (directory / f"{FLAT_PACKAGE_PREFIX}{ROOT_MODULE}.py").exists():
        return  # 源码树形态：使用真实包
    if _already_installed():
        return
    if _package_importable():
        return  # 已有可导入的包（例如显式指定了项目根）
    sys.meta_path.insert(0, FlatModuleResolver(directory))


install()
