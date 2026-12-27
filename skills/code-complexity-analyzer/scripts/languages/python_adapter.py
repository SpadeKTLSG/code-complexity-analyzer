#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Python 语言适配层

覆盖三个维度:
    圈复杂度 (CCN)   —— lizard
    认知复杂度 (CogC) —— lizard (cognitive 扩展, SonarSource 白皮书口径)
    可维护指数 (MI)   —— radon (只作参考, 不进判据链)
    耦合度            —— pydeps (循环依赖 + 扇入扇出)
"""

import os
import sys

from engines import lizard_engine, pydeps_engine, radon_engine
from graph import compute_degrees, find_cycles, nodes_in_cycles

LANG_NAME = "python"
LIZARD_LANG = "python"
EXTENSIONS = (".py", ".pyi")
FAKE_FILENAME = "snippet.py"


def _read_stdin():
    """从 stdin 读源码 (贴代码块时用)。"""
    data = sys.stdin.read()
    if not data.strip():
        raise ValueError("stdin 为空 —— 没有读到任何代码。请确认代码已通过管道传入。")
    return data


def analyze(target, thresholds, skip_coupling=False, top_n=0):
    """分析入口。返回符合工具契约的结果 dict。"""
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
        # ★ 先定好「互不相同的显示名」, 再分析 —— 否则同名文件会串味
        display_map = _display_map(files)
        for path in files:
            try:
                source = lizard_engine.read_source(path)
            except OSError:
                continue
            functions.extend(_analyze_source(path, source, display_map.get(path, _display(path))))

    # ---- 耦合度 ----
    coupling_graph = {"nodes": [], "edges": [], "cycles": []}
    coupling_by_file = {}

    if skip_coupling:
        unavailable.append({
            "dimension": "耦合度",
            "reason": "已用 --no-coupling 跳过",
        })
    else:
        project_root = _project_root(target)
        try:
            edges, modules = pydeps_engine.collect_edges(project_root, project_root)
        except Exception as exc:  # noqa: BLE001
            edges, modules = [], {}
            unavailable.append({
                "dimension": "耦合度",
                "reason": "pydeps 分析失败: %s" % exc,
            })

        # ★ pydeps 跑成功了 —— 即使没找到内部依赖, 该维度也是「评过」的
        #   (单文件项目本来就没有内部耦合 —— 那是「测了, 没有」, 不是「没测」)
        if not any(u["dimension"] == "耦合度" for u in unavailable):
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

            # 把耦合信息挂到「文件 → 类」上
            coupling_by_file = _map_coupling_to_files(modules, edges, degrees, in_cycle, display_map)

    # ---- 补耦合信息 & 汇总 ----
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
    """跑 lizard + radon, 返回函数列表。"""
    fns = lizard_engine.analyze_source(filename, source, LIZARD_LANG)

    # MI 是文件级的 —— 挂到该文件的每个函数上 (radon 只能给文件级分)
    mi_info = radon_engine.analyze_source(source)

    result = []
    for fn in fns:
        item = dict(fn)
        item["file"] = display_name
        item["maintainability_index"] = mi_info["maintainability_index"]
        item["radon_rank"] = mi_info["rank"]
        result.append(item)
    return result


def _display(path):
    """把绝对路径转成相对于当前工作目录的短路径。"""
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

    ★ 为什么要这个 —— 同一个项目里常有同名文件 (如 4 个 plugin 各有一个
      func/alg_compute.py)。若都显示成 `alg_compute.py`, 报告里就会出现
      4 行同名函数, 读者分不清谁是谁 —— 结论直接没法用。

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

        # 重名 —— 逐级向上补目录段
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


def _project_root(target):
    """推断项目根 —— 用于 pydeps 扫描与内部/外部模块判定。"""
    if target == "-":
        return os.getcwd()
    target_abs = os.path.abspath(target)
    if os.path.isfile(target_abs):
        return os.path.dirname(target_abs)
    return target_abs


def _map_coupling_to_files(modules, edges, degrees, in_cycle, display_map=None):
    """
    把模块级的耦合信息映射到文件级。

    返回: {文件显示名: {"import_count": int, "fan_in": int, "fan_out": int, "in_cycle": bool}}

    ★ 只归因给「被分析的那些文件」—— 依赖图是整个项目的 (项目级视角),
      但函数级结论只能引用它自己所在文件的耦合数。若把图里其它同名
      文件 (如 test_detail_sync 的 data_store.py) 也算进来, 数字会被
      张冠李戴 —— 报告里同一个函数会挂着别人的依赖数。

    ★ 按「物理路径」归并, 不按文件名 —— 同一个项目里常有同名文件
      (如 4 个 plugin 各有一个 func/alg_compute.py)。按文件名归并
      会把不同文件的耦合数混在一起, 结论直接失真。
    """
    result = {}
    display_map = display_map or {}
    analyzed = {_norm(path) for path in display_map}

    # 模块 → 源文件 (物理路径绝对值, 用来做身份标识)
    module_to_path = {}
    for name, info in modules.items():
        path = info.get("path")
        if path:
            module_to_path[name] = os.path.abspath(path)

    for module_name, abs_path in module_to_path.items():
        if analyzed and _norm(abs_path) not in analyzed:
            continue  # 不在本次分析范围内 —— 不归因给任何函数
        info = modules[module_name]
        deg = degrees.get(module_name, {})
        file_name = display_map.get(abs_path) or _display(abs_path)
        entry = result.setdefault(file_name, {
            "import_count": 0,
            "fan_in": 0,
            "fan_out": 0,
            "in_cycle": False,
        })
        # 只数项目内部的直接依赖
        internal_imports = [i for i in info.get("imports", [])
                            if i in modules and i != module_name]
        entry["import_count"] = max(entry["import_count"], len(internal_imports))
        entry["fan_in"] = max(entry["fan_in"], deg.get("fan_in", 0))
        entry["fan_out"] = max(entry["fan_out"], deg.get("fan_out", 0))
        if module_name in in_cycle:
            entry["in_cycle"] = True

    return result


def _norm(path):
    """路径归一 (Windows 下大小写不敏感) —— 用作「同一个文件」的判定键。"""
    try:
        return os.path.normcase(os.path.abspath(path))
    except (OSError, ValueError):
        return path


def _sort_and_trim(functions, top_n):
    """按 (认知复杂度, 圈复杂度) 降序排 —— 认知复杂度优先, 因为它更贴近「人读起来费劲」。"""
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
