#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
pydeps 封装 —— Python 侧依赖图 (产边)

★ 踩坑提醒:
  1. pydeps 输出带 UTF-8 BOM (Windows) —— 必须用 utf-8-sig 读。
  2. pydeps 吃的是「包目录」, 单个文件也能跑但上下文会不全。
  3. pydeps 的输出是 JSON —— 但可能被它的 logger 混入额外文本。
     这里做「从第一个 { 到最后一个 } 截取」的兜底。
  4. ★★ pydeps 靠 modulefinder 追 import —— 而 modulefinder 只能找到
     「真正能 import 到」的模块。所以 import 根必须在 sys.path 上,
     否则模块名对不上 -> 该模块的 imports 全丢 -> 依赖边归属丢失。
     (详见 _find_import_root 的说明)
  5. ★★ pydeps 会把同一个物理文件注册成两个模块名 (别名重复) ——
     节点数虚高、扇入翻倍。见 _normalize_graph 的「① 模块别名重复」。
  6. ★★ pydeps 会把「导入子模块必然加载父包」记成一条 import 边 ——
     这是导入子模块的副产品, 不是独立依赖。见 _normalize_graph 的
     「② 祖先包副产品边」。

★ 产边口径: 只保留「项目内部」的依赖 —— 第三方库 (os / json / requests…)
  不是耦合度关心的对象, 混进来会把扇出数撑爆。
"""

import ast
import json
import os
import subprocess
import sys

try:
    import pydeps  # noqa: F401
    _PYDEPS_AVAILABLE = True
except ImportError:
    _PYDEPS_AVAILABLE = False


def is_available():
    return _PYDEPS_AVAILABLE


def _extract_json(text):
    """从可能混有杂讯的输出里截出 JSON 主体。"""
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        return None
    try:
        return json.loads(text[start:end + 1])
    except json.JSONDecodeError:
        return None


def _relative_target(target_abs, root):
    """目标相对 import 根的路径 —— 传相对路径给 pydeps。"""
    try:
        rel = os.path.relpath(target_abs, root)
    except ValueError:
        return None
    if rel.startswith(".."):
        return None
    return rel.replace("\\", "/")


def _has_real_imports(modules, target_abs):
    """目标目录内的模块是否拿到了非空 imports (名字对上了的标志)。"""
    for name, info in modules.items():
        path = info.get("path")
        if not path:
            continue
        try:
            if not os.path.abspath(path).startswith(target_abs):
                continue
        except (ValueError, TypeError):
            continue
        if info.get("imports"):
            return True
    return False


def _run_pydeps(rel_target, cwd, extra_sys_path=None):
    """
    跑一次 pydeps, 返回 (edges, modules, ok)。

    extra_sys_path —— ★ 追加到 PYTHONPATH 的目录 (import 根)。
    没有它, modulefinder 追不到「源码 import 名与目录层级不一致」的模块。
    """
    env = dict(os.environ)
    if extra_sys_path:
        existing = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = (extra_sys_path + os.pathsep + existing) if existing else extra_sys_path

    cmd = [sys.executable, "-m", "pydeps", "--show-deps", "--nodot", "--no-output", rel_target]
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=120, cwd=cwd, env=env)
    except (subprocess.TimeoutExpired, OSError):
        return [], {}, False

    # ⚠️ 坑 1 —— utf-8-sig 兼容 BOM
    stdout = proc.stdout.decode("utf-8-sig", errors="replace")
    data = _extract_json(stdout)
    if not data:
        return [], {}, False

    modules = {}
    for name, info in data.items():
        if not isinstance(info, dict):
            continue
        modules[name] = {
            "path": info.get("path"),
            "imports": [i for i in (info.get("imports") or []) if isinstance(i, str)],
            "imported_by": [i for i in (info.get("imported_by") or []) if isinstance(i, str)],
        }

    root = os.path.abspath(cwd)
    edges = []
    for name, info in modules.items():
        for target_module in info["imports"]:
            # ⚠️ pydeps 会把包自身列进自己的 imports (包 __init__ 导入子模块时的产物)
            #    这类自环不是真的循环依赖 —— 过滤掉, 否则噪音淹没真问题
            if target_module == name:
                continue
            # 排除第三方与标准库 —— 只保留项目内部的依赖
            if _is_external(target_module, modules, root):
                continue
            edges.append((name, target_module))

    return edges, modules, True


def _find_import_root(target):
    """
    ★ 找到「正确的 import 根」—— 让 pydeps 能真正 import 到被分析模块。

    ## 为什么要找 (本机实测踩出来的坑)

    pydeps 内部靠 modulefinder 追 import。**modulefinder 只能找到「真正能
    被 import 到」的模块** —— 也就是说, import 根必须在 sys.path 上。

    假设源码写:
        from plugin.auto_recompute.func import X
    而文件实际在 `<项目根>/main/plugin/auto_recompute/xxx.py`。
    那 import 根就是 `<项目根>/main` (因为源码里没有 `main.` 这一层)。

    若没把 import 根加进 sys.path:
        - pydeps 把模块名推成 `main.plugin.auto_recompute.xxx`
        - 而源码 import 的是 `plugin.auto_recompute.xxx`
        - **名字对不上 -> modulefinder 追不到 -> 该模块的 imports 全是 None**
        - -> 依赖边归属丢失 -> 扇入扇出算成 0 -> 耦合度结论失真

    ## 怎么找

    从 target 往上逐层试, 每层都把该层加进 PYTHONPATH 再跑一次 pydeps,
    判据: **被分析目标里的模块拿到了非空 imports** —— 说明名字对上了。

    返回 (import_root, target_relative_to_root, edges, modules)
    """
    target_abs = os.path.abspath(target)
    candidates = []

    if os.path.isdir(target_abs):
        candidates.append(target_abs)
    parent = os.path.dirname(target_abs)
    candidates.append(parent)

    # 往上最多试 6 层 (项目根通常就在上面几层)
    current = candidates[0]
    for _ in range(6):
        parent = os.path.dirname(current)
        if not parent or parent == current:
            break
        candidates.append(parent)
        current = parent

    best = None
    for root in candidates:
        if not os.path.isdir(root):
            continue
        rel = _relative_target(target_abs, root)
        if rel is None:
            continue
        # ★ 把候选根加进 PYTHONPATH —— 让 modulefinder 能找到模块
        edges, modules, ok = _run_pydeps(rel, root, extra_sys_path=root)
        if not ok:
            continue
        # 判据: 被分析目标里的模块有没有拿到非空 imports
        if _has_real_imports(modules, target_abs):
            return root, rel, edges, modules
        if best is None:
            best = (root, rel, edges, modules)

    if best:
        return best
    return candidates[0], _relative_target(target_abs, candidates[0]) or target_abs, [], {}


def collect_edges(target, project_root=None):
    """
    用 pydeps 收集依赖边。

    参数:
        target        —— 待分析的路径 (包目录或文件)
        project_root —— 候选的项目根; 为 None 时**自动探测 import 根**

    返回: (edges, modules_info)
        edges       —— [(src, dst), ...]  src 依赖 dst
        modules_info —— {模块名: {"path": ..., "imports": [...], "imported_by": [...]}}
    """
    if not _PYDEPS_AVAILABLE:
        raise RuntimeError("pydeps 未安装")

    # ★ 自动探测 import 根 —— 名字对不上会导致依赖边归属丢失
    root, _rel, edges, modules = _find_import_root(target)
    edges, modules = _normalize_graph(edges, modules, root)
    return edges, modules


# ========== ★ 图归一化 —— 修 pydeps 原始输出的三类噪音 ==========


def _package_has_real_content(path):
    """
    判断一个包的 __init__.py 是否「只有壳」。

    空壳包 (只有文档字符串 / 只有 import) 不承载任何业务定义 ——
    「导入它的子模块」必然会先加载它, 这是导入行为的副产品,
    不是一条独立依赖。见 _normalize_graph 的「① 祖先包副产品边」。

    返回 True = 有实质内容 (类 / 函数 / 常量); False = 空壳。
    """
    try:
        tree = ast.parse(_read_text(path))
    except (OSError, SyntaxError, ValueError):
        # 读不了 / 语法错 —— 保守当作「有内容」, 宁可多留一条边
        return True

    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            continue
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            continue  # 文档字符串
        return True
    return False


def _read_text(path):
    """读源码 —— utf-8-sig 兼容 Windows BOM (坑 4)。"""
    with open(path, "r", encoding="utf-8-sig") as handle:
        return handle.read()


def _canonical_name(path, import_root):
    """物理路径 -> 规范模块名 (相对 import 根的包路径)。"""
    try:
        rel = os.path.relpath(os.path.abspath(path), import_root)
    except ValueError:
        return None
    if rel.startswith(".."):
        return None
    rel = rel.replace("\\", "/")
    if rel == "__init__.py":
        # import 根自身 —— 用它的目录名
        return os.path.basename(os.path.abspath(import_root))
    if rel.endswith("/__init__.py"):
        rel = rel[:-len("/__init__.py")]
    elif rel.endswith(".py"):
        rel = rel[:-3]
    return rel.replace("/", ".")


def _collect_source_import_names(paths):
    """
    扫一遍源码, 收集「项目内部真正被 import 到的模块名」。

    用途 —— 判定 pydeps 给出的多个别名里哪个是「真名」。
    判据是源码 import 语句里实际写的名字, 而不是「相对 import 根的路径」
    —— 后者会随 import 根的探测结果漂移, 同一次分析里可能自相矛盾。

    返回: set(模块名)
    """
    names = set()
    for path in paths:
        try:
            tree = ast.parse(_read_text(path))
        except (OSError, SyntaxError, ValueError):
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    names.add(alias.name)
            elif isinstance(node, ast.ImportFrom):
                if node.level:
                    continue  # 相对 import —— 名字跟包层级走, 不作数
                base = node.module or ""
                for alias in node.names:
                    names.add("%s.%s" % (base, alias.name) if base else alias.name)
                if base:
                    names.add(base)
    return names


def _normalize_graph(edges, modules, import_root):
    """
    归一化 pydeps 的原始依赖图 —— 修三类噪音。

    ## ① 祖先包副产品边 (必须最先做)

    Python 的导入语义: `from config.ex_config import BizEx` 会**先加载
    `config` 这个包**再加载 `config.ex_config`。pydeps 把这个加载顺序
    也记成了一条边 —— 但它不是独立依赖, 是导入子模块的副产品。

    判据: 边 (S → P) 中, P 是个**空壳包**, 且 S 还直接依赖了 P 的
    某个子模块 (P.xxx) —— 那么 S→P 就是副产品, 剔除。

    ★ 必须在「模块名归一化」**之前**做 —— 因为「带根名前缀」
    (如 `main.config` vs `config`) 只在 pydeps 的原始名里看得到。

    ## ② __main__ 合成节点

    pydeps 为分析目标造一个 `__main__` 节点, 里面塞满了
    「目标包内所有模块的 import 的并集」—— 那是几十上百条假边。
    真实依赖体现在各模块自己的 imports 上。

    ## ③ 模块别名重复

    同一个**物理文件**会被注册成两个模块名 (带 import 根前缀的
    `main.config.ex_config` 与不带前缀的 `config.ex_config`)。
    不归一 -> 节点数虚高、扇入直接翻倍。

    归一规则: 规范名 = 物理路径相对 import 根的包路径 (唯一且确定)。
    """
    # ---- ① 祖先包副产品边 (在原始名上判) ----
    name2path = {}
    for name, info in modules.items():
        path = info.get("path")
        if path:
            name2path[name] = os.path.abspath(path)

    empty_packages = set()
    for name, path in name2path.items():
        if os.path.basename(path) == "__init__.py" and not _package_has_real_content(path):
            empty_packages.add(name)

    raw_children = {}
    for src, dst in edges:
        raw_children.setdefault(src, set()).add(dst)

    kept = []
    for src, dst in edges:
        if dst in empty_packages and any(x.startswith(dst + ".") for x in raw_children.get(src, ())):
            continue  # 副产品边
        kept.append((src, dst))

    # ---- ③ 模块别名归一 ----
    path2names = {}
    for name, path in name2path.items():
        path2names.setdefault(path, []).append(name)

    # ★ 规范名的判据 = 「源码里实际是怎么 import 它的」
    #   同一个物理文件可能有多个别名 (如 `config.ex_config` 与
    #   `main.config.ex_config`)。哪个是「真名」? 看源码 import 语句
    #   用的是哪个 —— 源码写 `from config.ex_config import X`,
    #   那 `config.ex_config` 就是这个文件在本项目里的规范名。
    #   靠「相对 import 根的路径」反推是不行的 —— import 根选哪一层
    #   取决于探测结果, 同一次分析里可能自相矛盾 (根 = pkg 时叫 `real`,
    #   根 = pkg 的父目录时叫 `pkg.real`)。
    source_names = _collect_source_import_names(name2path.values())

    canon_of_path = {}
    for path, names in path2names.items():
        matching = [n for n in names if n in source_names]
        if matching:
            # 多个都命中 -> 取段数少的 (更接近源码的 import 写法)
            canon = sorted(matching, key=lambda n: (len(n.split(".")), len(n), n))[0]
        else:
            # 一个都没命中 -> 退化成「最短的那个名」(纯确定性兜底)
            canon = sorted(names, key=lambda n: (len(n.split(".")), len(n), n))[0]
        canon_of_path[path] = canon

    name2canon = {}
    for path, names in path2names.items():
        for name in names:
            name2canon[name] = canon_of_path[path]

    # ---- 汇总边 ----
    normalized = set()
    for src, dst in kept:
        if src == "__main__" or dst == "__main__":
            continue  # ② 合成节点
        s = name2canon.get(src, src)
        d = name2canon.get(dst, dst)
        if s == d:
            continue  # 自环 (坑 14)
        normalized.add((s, d))

    # ---- 模块表同步归一 ----
    # ★ imports 必须与「最终边集」一致 —— 否则「直接依赖数」会把
    #   已被剔除的祖先包副产品算进去, 与扇出对不上, 同一维度两个口径。
    out_neighbors = {}
    in_neighbors = {}
    for src, dst in normalized:
        out_neighbors.setdefault(src, []).append(dst)
        in_neighbors.setdefault(dst, []).append(src)

    new_modules = {}
    for name, info in modules.items():
        path = info.get("path")
        if not path:
            continue
        canon = name2canon.get(name)
        if not canon:
            continue
        entry = new_modules.setdefault(canon, {
            "path": path,
            "imports": [],
            "imported_by": [],
        })
        for item in out_neighbors.get(canon, ()):
            if item not in entry["imports"]:
                entry["imports"].append(item)
        for item in in_neighbors.get(canon, ()):
            if item not in entry["imported_by"]:
                entry["imported_by"].append(item)

    return sorted(normalized), new_modules


def _is_external(module_name, modules, project_root):
    """判断一个模块是不是「项目外部的」(标准库 / 第三方)。"""
    if module_name in modules:
        return False
    # 模块自身带路径且路径在项目内 → 内部
    info = modules.get(module_name)
    if info and info.get("path"):
        try:
            return not os.path.abspath(info["path"]).startswith(project_root)
        except (ValueError, TypeError):
            return True
    # 顶层名带点 (os.path) → 标准库 / 第三方
    return True


def module_display_name(module_name, project_root):
    """把模块名转成人类可读的形式 (去掉绝对路径前缀)。"""
    if os.path.isabs(module_name):
        try:
            rel = os.path.relpath(module_name, project_root)
            return rel.replace("\\", "/")
        except ValueError:
            return module_name
    return module_name
