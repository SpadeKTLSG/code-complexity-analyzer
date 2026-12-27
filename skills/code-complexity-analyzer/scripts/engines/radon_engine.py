#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
radon 封装 —— 可维护指数 (MI) 与 A–F 等级

★ 只取 MI 与等级, 不取 radon 的圈复杂度。
  理由: 同一维度只用一个引擎 —— lizard 与 radon 对
  同一段 Python 的 CCN 可能差 1 (elif 链计数口径不同), 并列展示会让读者
  以为数据矛盾。圈复杂度一律以 lizard 为准。
"""

try:
    from radon.metrics import mi_visit
    _RADON_AVAILABLE = True
except ImportError:
    _RADON_AVAILABLE = False


def is_available():
    return _RADON_AVAILABLE


def analyze_source(source):
    """
    分析源码, 返回 {"maintainability_index": float|None, "rank": "A"~"F"}。

    MI 的等级划分 (微软口径):
        A = 100..21  (可维护性高)
        B = 20..11
        C = 10..6
        D = 5..3
        E = 2..1
        F = 0..0
    """
    if not _RADON_AVAILABLE:
        return {"maintainability_index": None, "rank": None}

    try:
        score = mi_visit(source, True)
    except Exception:
        # radon 对语法错误的代码会抛 —— 这是「不可评」, 不是「0 分」
        return {"maintainability_index": None, "rank": None}

    if score is None:
        return {"maintainability_index": None, "rank": None}

    return {
        "maintainability_index": round(float(score), 2),
        "rank": _to_rank(float(score)),
    }


def _to_rank(score):
    if score >= 21:
        return "A"
    if score >= 11:
        return "B"
    if score >= 6:
        return "C"
    if score >= 3:
        return "D"
    if score >= 1:
        return "E"
    return "F"
