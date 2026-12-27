#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Java 语言适配层

覆盖三个维度:
    圈复杂度 (CCN)   —— lizard
    认知复杂度 (CogC) —— lizard (cognitive 扩展, SonarSource 白皮书口径)
    耦合度            —— jdeps (类级依赖; 需先编译, 无 class 时降级)

★ 降级策略 (作者 2026-12-26 裁定): 找不到 .class 时,
  耦合度标「不可评」并说明怎么编译 —— CCN / CogC 照常出。
  绝不因为耦合度不可评就整个分析失败。
"""

import os
import sys

from engines import jdeps_engine, lizard_engine
from graph import compute_degrees, find_cycles, nodes_in_cycles

LANG_NAME = "java"
LIZARD_LANG = "java"
EXTENSIONS = (".java",)
FAKE_FILENAME = "snippet.java"


def _read_stdin():
    data = sys.stdin.read()
    if not data.strip():
        raise ValueError("stdin 为空 —— 没有读到任何代码。请确认代码已通过管道传入。")
    return data


def analyze(target, thresholds, skip_coupling=False, top_n=0):
    unavailable = []
    functions = []
    files = []

    if target == "-":
        source = _read_stdin()
        files = ["<stdin>"]
        functions = _analyze_source(FAKE_FILENAME, source, "<stdin>")
        display_map = {}
    else:
        target_abs = os.path.abspath(target)
        if not os.path.exists(target_abs):
            raise FileNotFoundError(target)
        files = lizard_engine.find_source_files(target_abs, EXTENSIONS)
        # ★ 先定好「互不相同的显示名」, 再分析 —— 否则同名类会串味
        display_map = _display_map(files)
        for path in files:
            try:
                source = lizard_engine.read_source(path)
            except OSError:
                continue
            functions.extend(_analyze_source(path, source, display_map.get(path, _display(path))))

    # ---- 耦合度 (jdeps) ----
    coupling_graph = {"nodes": [], "edges": [], "cycles": []}
    coupling_by_file = {}

    if skip_coupling:
        unavailable.append({
            "dimension": "耦合度",
            "reason": "已用 --no-coupling 跳过",
        })
    else:
        class_root, found = jdeps_engine.find_class_roots(
            os.getcwd() if target == "-" else target_abs)
        if not found:
            unavailable.append({
                "dimension": "耦合度",
                "reason": (
                    "未找到已编译的 .class 文件 —— jdeps 需要 class 文件才能分析依赖。"
                    "请先编译项目（Maven: mvn -q compile；Gradle: gradlew classes），"
                    "或用 --no-coupling 跳过耦合度维度。"
                ),
            })
        else:
            edges, reason = jdeps_engine.collect_edges(class_root)
            if reason:
                # jdeps 跑不起来 —— 该维度不可评
                unavailable.append({
                    "dimension": "耦合度",
                    "reason": reason,
                })
            else:
                # ★ jdeps 跑成功了 —— 即使没找到内部依赖, 该维度也是「评过」的
                #   (单类项目本来就没有内部耦合 —— 那是「测了, 没有」, 不是「没测」)
                cycles = find_cycles(edges)
                degrees = compute_degrees(edges)
                in_cycle = nodes_in_cycles(cycles)

                coupling_graph = {
                    "nodes": [
                        {
                            "id": name,
                            "fan_in": degrees.get(name, {}).get("fan_in", 0),
                            "fan_out": degrees.get(name, {}).get("fan_out", 0),
                            "in_cycle": name in in_cycle,
                        }
                        for name in sorted(degrees.keys())
                    ],
                    "edges": [{"from": s, "to": d} for s, d in edges],
                    "cycles": cycles,
                }

                source_index = jdeps_engine.build_source_index(files)
                coupling_by_file = _map_coupling_to_files(
                    source_index, edges, degrees, in_cycle, display_map)

    for fn in functions:
        key = fn.get("file")
        info = coupling_by_file.get(key)
        if info is None:
            fn["coupling"] = {
                "import_count": None,
                "fan_in": None,
                "fan_out": None,
                "in_cycle": False,
            }
        else:
            fn["coupling"] = info

    functions = _sort_and_trim(functions, top_n)

    result = {
        "schema_version": "1.0",
        "ok": True,
        "language": LANG_NAME,
        "target": target,
        "summary": _summarize(functions, files),
        "functions": functions,
        "coupling_graph": coupling_graph,
    }
    result["_unavailable"] = unavailable
    return result


def _analyze_source(filename, source, display_name):
    fns = lizard_engine.analyze_source(filename, source, LIZARD_LANG)
    result = []
    for fn in fns:
        item = dict(fn)
        item["file"] = display_name
        # Java 侧不跑 radon —— MI 是 Python 专属口径
        item["maintainability_index"] = None
        item["radon_rank"] = None
        result.append(item)
    return result


def _display(path):
    try:
        rel = os.path.relpath(path, os.getcwd())
        if not rel.startswith(".."):
            return rel.replace("\\", "/")
    except ValueError:
        pass
    return os.path.basename(path)


def _display_map(paths):
    """
    给一组文件分配「互不相同的显示名」。

    ★ 为什么要这个 —— 同一个项目里常有同名类 (如多个模块各有一个
      Order.java)。若都显示成 `Order.java`, 报告里就会出现多行同名,
      读者分不清谁是谁 —— 结论直接没法用。

    规则: 短名唯一就用短名; 重名则逐级向上补目录, 直到唯一。
    """
    by_basename = {}
    for path in paths:
        by_basename.setdefault(os.path.basename(path), []).append(path)

    mapping = {}
    for basename, group in by_basename.items():
        if len(group) == 1:
            mapping[group[0]] = basename
            continue

        depth = 1
        while True:
            tentative = {}
            ok = True
            for path in group:
                parts = _path_parts(path)
                key = "/".join(parts[-depth - 1:]) if len(parts) > depth else "/".join(parts)
                if key in tentative and tentative[key] != path:
                    ok = False
                    break
                tentative[key] = path
            if ok or depth > 12:
                for path in group:
                    parts = _path_parts(path)
                    key = "/".join(parts[-depth - 1:]) if len(parts) > depth else "/".join(parts)
                    mapping[path] = key
                break
            depth += 1
    return mapping


def _path_parts(path):
    """路径拆成段 (去掉盘符与空段)。"""
    normalized = os.path.abspath(path).replace("\\", "/")
    return [p for p in normalized.split("/") if p]


def _map_coupling_to_files(source_index, edges, degrees, in_cycle, display_map=None):
    """
    把类级耦合映射到文件级。

    返回: {文件显示名: {"import_count", "fan_in", "fan_out", "in_cycle"}}

    ★ 只归因给「被分析的那些文件」—— 依赖图是整个 class 根的,
      但函数级结论只能引用它自己所在文件的耦合数。
    """
    result = {}
    display_map = display_map or {}
    analyzed = {_norm(path) for path in display_map}

    for src, dst in edges:
        src_file = source_index.get(src)
        dst_file = source_index.get(dst)
        if not src_file:
            continue
        if analyzed and _norm(src_file) not in analyzed:
            continue
        display = display_map.get(os.path.abspath(src_file)) or _display(src_file)
        entry = result.setdefault(display, {
            "import_count": 0,
            "fan_in": 0,
            "fan_out": 0,
            "in_cycle": False,
        })
        entry["import_count"] += 1

    for class_name, deg in degrees.items():
        path = source_index.get(class_name)
        if not path:
            continue
        if analyzed and _norm(path) not in analyzed:
            continue
        display = display_map.get(os.path.abspath(path)) or _display(path)
        entry = result.setdefault(display, {
            "import_count": 0,
            "fan_in": 0,
            "fan_out": 0,
            "in_cycle": False,
        })
        entry["fan_in"] = max(entry["fan_in"], deg.get("fan_in", 0))
        entry["fan_out"] = max(entry["fan_out"], deg.get("fan_out", 0))
        if class_name in in_cycle:
            entry["in_cycle"] = True

    return result


def _norm(path):
    """路径归一 (Windows 下大小写不敏感) —— 用作「同一个文件」的判定键。"""
    try:
        return os.path.normcase(os.path.abspath(path))
    except (OSError, ValueError):
        return path


def _sort_and_trim(functions, top_n):
    functions = sorted(
        functions,
        key=lambda f: (
            f.get("cognitive_complexity") or 0,
            f.get("cyclomatic_complexity") or 0,
        ),
        reverse=True,
    )
    if top_n and top_n > 0:
        functions = functions[:top_n]
    return functions


def _summarize(functions, files):
    ccns = [f.get("cyclomatic_complexity") or 0 for f in functions]
    cogcs = [f.get("cognitive_complexity") or 0 for f in functions]
    nlocs = [f.get("nloc") or 0 for f in functions]
    worst = None
    if functions:
        worst = functions[0].get("name")
    return {
        "file_count": len(files),
        "function_count": len(functions),
        "total_nloc": sum(nlocs),
        "max_ccn": max(ccns) if ccns else 0,
        "max_cognitive": max(cogcs) if cogcs else 0,
        "worst_offender": worst,
    }
