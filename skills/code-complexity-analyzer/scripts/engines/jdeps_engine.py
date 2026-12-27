#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
jdeps 封装 —— Java 侧依赖图 (产边)

★ 踩坑提醒:
  1. jdeps 吃的是 .class, 不是 .java —— 必须先编译。
     找不到 class 时返回 unavailable, 由调用方降级 (不是整体失败)。
  2. jdeps 不在 PATH 上的情况很常见 —— 要从 java.home 推导。
  3. -verbose:class 的输出格式是「对齐的列」, 用 split() 切, 不能按固定宽度切。
  4. java.base / java.lang 等 JDK 模块不是「项目内部依赖」—— 要排除。

产边口径: 类级依赖 (verbose:class) —— 比包级更精确, 能定位到「谁依赖了谁」。
"""

import os
import re
import subprocess

# jdeps 输出的一行: "   com.demo.svc.OrderService    -> com.demo.core.Order    classes"
_EDGE_RE = re.compile(r"^\s*(\S+)\s+->\s+(\S+)\s+(\S+)\s*$")

# JDK 自带模块 —— 不是项目内部的耦合
_JDK_MODULES = {
    "java.base", "java.desktop", "java.logging", "java.management",
    "java.naming", "java.net.http", "java.prefs", "java.rmi", "java.scripting",
    "java.se", "java.security.jgss", "java.security.sasl", "java.sql",
    "java.sql.rowset", "java.transaction.xa", "java.xml", "java.xml.crypto",
}


def find_jdeps():
    """
    找 jdeps 可执行文件。

    顺序: PATH → JAVA_HOME → 从 java.home 属性推导 → java 可执行文件的同级 JDK 目录。
    返回路径字符串, 找不到返回 None。

    ★ 不硬编码任何绝对路径 —— 所有候选路径都由运行环境推导。
      (硬编码某个盘符下的 JDK 安装目录既不可移植, 也会被自检脚本判为违规)
    """
    exe_name = "jdeps.exe" if os.name == "nt" else "jdeps"

    # 1) PATH 上直接有 jdeps
    from shutil import which
    found = which(exe_name)
    if found:
        return found

    # 2) JAVA_HOME
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        candidate = os.path.join(java_home, "bin", exe_name)
        if os.path.isfile(candidate):
            return candidate

    # 3) 问 JVM 自己要 java.home
    java_home = _java_home_from_runtime()
    if java_home:
        candidate = os.path.join(java_home, "bin", exe_name)
        if os.path.isfile(candidate):
            return candidate

    # 4) 从 java 可执行文件的位置反推 —— 同一安装根下往往有多个 JDK
    #    (如 <root>/jdk-21/bin/java.exe -> <root>/jdk-21/bin/jdeps.exe 已试过,
    #     再扫 <root>/*/bin/jdeps.exe 找兄弟版本)
    java_exe = which("java")
    if java_exe:
        bin_dir = os.path.dirname(os.path.abspath(java_exe))
        install_root = os.path.dirname(bin_dir)
        try:
            entries = sorted(os.listdir(install_root))
        except OSError:
            entries = []
        for entry in entries:
            candidate = os.path.join(install_root, entry, "bin", exe_name)
            if os.path.isfile(candidate):
                return candidate

    return None


def _java_home_from_runtime():
    """跑 java -XshowSettings:properties -version 拿 java.home。"""
    from shutil import which
    java = which("java")
    if not java:
        return None
    try:
        proc = subprocess.run([java, "-XshowSettings:properties", "-version"],
                              capture_output=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return None
    text = (proc.stdout + proc.stderr).decode("utf-8", errors="replace")
    for line in text.splitlines():
        if "java.home" in line and "=" in line:
            return line.split("=", 1)[1].strip()
    return None


def find_class_roots(target):
    """
    找出可交给 jdeps 的 class 根目录。

    策略: 从目标路径向上找含 class 文件的目录 (target/classes / build/classes/...),
    找不到就找目标路径自身。返回 (class_root, found_class_files_count)。
    """
    target_abs = os.path.abspath(target)
    candidates = []

    if os.path.isdir(target_abs):
        candidates.append(target_abs)
        # 常见的 Maven / Gradle 输出目录
        for name in ("classes", "target/classes", "build/classes/java/main",
                     "target/test-classes", "build/classes/java/test"):
            candidates.append(os.path.join(target_abs, name.replace("/", os.sep)))
    else:
        # 单个 .java 文件 → 找它上层的 classes 目录
        parent = os.path.dirname(target_abs)
        for name in ("classes", "target/classes", "build/classes/java/main"):
            candidates.append(os.path.join(parent, name.replace("/", os.sep)))
        candidates.append(parent)

    for candidate in candidates:
        if not os.path.isdir(candidate):
            continue
        if _count_class_files(candidate, limit=1) > 0:
            return candidate, True
    return None, False


def _count_class_files(root, limit=None):
    count = 0
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in (".git", "__pycache__")]
        for name in filenames:
            if name.endswith(".class"):
                count += 1
                if limit and count >= limit:
                    return count
    return count


def collect_edges(class_root):
    """
    跑 jdeps 收集类级依赖边。

    返回: (edges, unavailable_reason)
        edges            —— [(src_class, dst_class), ...] 项目内部依赖
        unavailable_reason —— None 表示「jdeps 成功跑完了」;
                            否则是「为什么不可评」的人话说明
    ★ 关键区分: jdeps 跑成功但没找到内部依赖 -> 返回 ( [], None )
      —— 那是「测了, 没有耦合」, 不是「没测成」。
    """
    jdeps = find_jdeps()
    if not jdeps:
        return [], ("找不到 jdeps —— 请确认已安装 JDK（jdeps 位于 JDK 的 bin 目录）。"
                    "可安装 JDK 21+ 后重试，或用 --no-coupling 跳过耦合度分析。")

    cmd = [jdeps, "-verbose:class", "-filter:none", class_root]
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=180)
    except subprocess.TimeoutExpired:
        return [], "jdeps 执行超时（超过 180 秒）—— 依赖图过大或 class 目录异常。"
    except OSError as exc:
        return [], "无法执行 jdeps: %s" % exc

    stdout = proc.stdout.decode("utf-8", errors="replace")
    stderr = proc.stderr.decode("utf-8", errors="replace")

    edges = []
    for line in stdout.splitlines():
        match = _EDGE_RE.match(line)
        if not match:
            continue
        src, dst, origin = match.group(1), match.group(2), match.group(3)
        # origin 是依赖的来源 (classes / jar 名) —— 只有指向本 class_root 的才算内部
        if origin not in ("classes", os.path.basename(class_root.rstrip("/\\"))):
            continue
        # 排除 JDK 自带模块
        if dst.split(".")[0] in ("java", "javax", "jdk", "sun", "com.sun"):
            continue
        if src.split(".")[0] in ("java", "javax", "jdk", "sun", "com.sun"):
            continue
        edges.append((src, dst))

    # ★ jdeps 跑失败才算「不可评」; 跑成功但没边 = 「测了, 没有耦合」
    if proc.returncode != 0 and not edges:
        return [], "jdeps 执行失败（退出码 %d）: %s" % (
            proc.returncode, (stderr.strip().splitlines() or ["(无错误输出)"])[0])

    return edges, None


def class_to_source(class_name, source_index):
    """
    把类名映射回源文件。

    source_index: {"com.demo.svc.OrderService": "src/com/demo/svc/OrderService.java"}
    返回源文件路径, 找不到返回 None。
    """
    return source_index.get(class_name)


def build_source_index(java_files):
    """
    从 .java 文件列表构建「类全名 → 源文件路径」的索引。

    做法: 读每个文件的头部, 取 package 声明 + 主类名。
    """
    index = {}
    for path in java_files:
        try:
            with open(path, "r", encoding="utf-8-sig", errors="replace") as fh:
                head = fh.read(8192)
        except OSError:
            continue
        package = ""
        match = re.search(r"^\s*package\s+([\w.]+)\s*;", head, re.M)
        if match:
            package = match.group(1)
        cls = re.search(r"\b(?:class|interface|enum|record|@interface)\s+(\w+)", head)
        if not cls:
            continue
        full = "%s.%s" % (package, cls.group(1)) if package else cls.group(1)
        index[full] = path
    return index
