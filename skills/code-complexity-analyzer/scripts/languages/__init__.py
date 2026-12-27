#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
语言适配层 —— 新增语言只加一个模块, 上层不动。

★ 关键约定 (见 core/工具契约.md):
  引擎细节不外泄 —— 每个适配层负责把自己的引擎输出归一成统一契约。
"""

import sys

# ⚠️ 禁止写 .pyc —— 必须在导入子模块之前设置 (理由同 engines/__init__.py)
sys.dont_write_bytecode = True

from languages import java_adapter, python_adapter  # noqa: E402

_ADAPTERS = {
    python_adapter.LANG_NAME: python_adapter,
    java_adapter.LANG_NAME: java_adapter,
}


def get_adapter(language):
    """按语言名取适配器。"""
    if language not in _ADAPTERS:
        raise ValueError("不支持的语言: %s (支持: %s)" % (language, ", ".join(_ADAPTERS)))
    return _ADAPTERS[language]


__all__ = ["get_adapter"]
