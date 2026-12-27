#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
lizard 封装 —— 圈复杂度 (CCN) + 认知复杂度 (CogC)

★ 踩坑提醒 (改这个文件前先看这份 —— 都是本机实测踩出来的):
  1. `lizard -X json` 出的是 XML 不是 JSON —— 所以这里走 Python API 自己组装。
  2. 认知复杂度必须装载 cognitive 扩展, 否则字段不存在。
  3. 扩展不能单独装载 —— 必须用 get_extensions(['cognitive']),
     否则基础扩展缺失, lizard 会返回 nloc=0 / 空函数列表。
  4. lizard 靠文件扩展名选语言 —— 贴代码时必须给它一个带正确扩展名的假文件名。
  5. 源文件可能带 BOM —— 一律用 utf-8-sig 读。
"""

import os

try:
    from lizard import FileAnalyzer, get_extensions
    _LIZARD_AVAILABLE = True
except ImportError:
    _LIZARD_AVAILABLE = False


def is_available():
    return _LIZARD_AVAILABLE


def analyze_source(filename, source, lizard_language):
    """
    分析一段源码, 返回函数列表。

    参数:
        filename        —— 用于 lizard 识别语言的假文件名 (须带正确扩展名)
        source          —— 源码字符串
        lizard_language —— 'python' / 'java' 等

    返回: [{"name", "start_line", "end_line", "nloc",
            "cyclomatic_complexity", "cognitive_complexity", "token_count",
            "parameter_count"}]
    """
    if not _LIZARD_AVAILABLE:
        raise RuntimeError("lizard 未安装")

    # ⚠️ 坑 3 —— 必须用 get_extensions, 不能只给 cognitive 一个
    analyzer = FileAnalyzer(get_extensions(["cognitive"]))
    info = analyzer.analyze_source_code(filename, source)

    functions = []
    for fn in info.function_list:
        functions.append({
            "name": fn.name,
            "start_line": getattr(fn, "start_line", None),
            "end_line": getattr(fn, "end_line", None),
            "nloc": getattr(fn, "nloc", None),
            "cyclomatic_complexity": getattr(fn, "cyclomatic_complexity", None),
            # ⚠️ 坑 2 —— cognitive_complexity 由扩展注入, 缺失时为 None (不是 0)
            "cognitive_complexity": getattr(fn, "cognitive_complexity", None),
            "token_count": getattr(fn, "token_count", None),
            "parameter_count": getattr(fn, "parameter_count", None),
        })
    return functions


def read_source(path):
    """
    读源码文件。

    ⚠️ 坑 5 —— utf-8-sig 兼容「有 BOM」与「无 BOM」两种情况。
    """
    with open(path, "r", encoding="utf-8-sig", errors="replace") as fh:
        return fh.read()


def find_source_files(root, extensions, exclude_dirs=None):
    """
    递归找出待分析文件。

    exclude_dirs —— 默认排除的目录名 (如 target / node_modules / .git)
    """
    exclude_dirs = set(exclude_dirs or DEFAULT_EXCLUDES)
    result = []
    if os.path.isfile(root):
        if root.lower().endswith(extensions):
            result.append(root)
        return result
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames
                       if d not in exclude_dirs and not d.startswith(".")]
        for name in filenames:
            if name.lower().endswith(extensions):
                result.append(os.path.join(dirpath, name))
    return sorted(result)


DEFAULT_EXCLUDES = {
    "target", "build", "node_modules", "__pycache__", ".git", ".svn",
    "dist", "out", "bin", "obj", ".venv", "venv", "site-packages",
    ".mypy_cache", ".pytest_cache", ".tox", ".eggs",
}
