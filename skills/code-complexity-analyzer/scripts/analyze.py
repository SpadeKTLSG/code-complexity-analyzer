#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
代码复杂度评估工具 · 统一入口

三层结构:
    analyze.py          ← 本文件 · 统一入口 (按语言分流 / 归一化 / 出报告)
    engines/            ← 引擎封装 (lizard / radon / pydeps / jdeps)
    graph.py            ← 共享图算法 (环检测 / 扇入扇出) —— 两种语言共用
    languages/          ← 语言适配层 (python/ · java/)

用法:
    python analyze.py --lang java  --input src/Foo.java
    python analyze.py --lang java  --input src/            # 整目录
    python analyze.py --lang python --input -               # 从 stdin 读 (贴代码)
    python analyze.py --lang python --input app.py --format markdown

退出码:
    0 = 成功 (无论是否触发重构建议 —— 建议不是错误)
    1 = 环境缺失 / 参数错误 / 分析失败 (输出结构化错误)
"""

import argparse
import json
import os
import sys
from datetime import datetime

# ⚠️ 禁止写 .pyc —— 否则 scripts/ 下会冒出 __pycache__ 目录。
#    那些二进制产物会污染 Skill 本体，还会嵌入编译时的源码绝对路径
#    （产物不再可迁移）。★ 必须在 import 本地模块之前设置。
sys.dont_write_bytecode = True

# ⚠️ Windows 控制台默认编码可能是 GBK —— 强制 UTF-8, 否则中文输出会炸
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

# ⚠️ 允许从任意目录调用本脚本 —— 把脚本目录加进 sys.path
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

# ========== ★ 阈值的唯一可写源 ==========
# 文档只引用这里, 不复制数字 —— 复制即口径分裂。
# 默认值依据: lizard / SonarQube / PMD 的默认告警线 (均为 15)。
THRESHOLDS = {
    "cyclomatic_complexity": 15,   # 圈复杂度 · 业界宽松线
    "cognitive_complexity": 15,    # 认知复杂度 · Sonar / PMD 默认
    "nloc": 60,                    # 单函数去注释行数
    "import_count": 12,            # 单文件直接依赖数
    "fan_in": 10,                  # 扇入: 被多少模块依赖
    "fan_out": 10,                 # 扇出: 依赖多少模块
}

SUPPORTED_LANGUAGES = ("python", "java")

# 语言 → (扩展名集合, lizard 语言名)
LANG_MAP = {
    "python": ((".py", ".pyi"), "python"),
    "java": ((".java",), "java"),
}


def emit_error(code, message, hint=None, exit_code=1):
    """结构化错误 —— AI 拿到的是可解析的 JSON, 不是一坨栈回显。"""
    payload = {
        "schema_version": SCHEMA_VERSION,
        "ok": False,
        "error": {"code": code, "message": message},
    }
    if hint:
        payload["error"]["hint"] = hint
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    sys.exit(exit_code)


def check_environment(language):
    """环境自检 —— 缺什么就一行人话 + 安装命令, 然后退出。绝不半跑。"""
    # --- Python 引擎 ---
    missing = []
    for module, pkg in (("lizard", "lizard"), ("radon", "radon")):
        if language == "python" or module == "lizard":
            try:
                __import__(module)
            except ImportError:
                missing.append(pkg)
    if missing:
        pkgs = " ".join(missing)
        emit_error(
            "MISSING_DEPENDENCY",
            "缺少依赖库: %s —— 无法计算复杂度。" % ", ".join(missing),
            hint="安装命令: pip install %s" % pkgs,
        )
    if language == "python":
        try:
            import pydeps  # noqa: F401
        except ImportError:
            emit_error(
                "MISSING_DEPENDENCY",
                "缺少依赖库: pydeps —— 无法计算 Python 侧的耦合度。",
                hint="安装命令: pip install pydeps",
            )


SCHEMA_VERSION = "1.0"


def parse_args(argv):
    p = argparse.ArgumentParser(
        prog="analyze.py",
        description="代码复杂度评估 · 圈复杂度 / 认知复杂度 / 耦合度",
    )
    p.add_argument("--lang", required=True, choices=SUPPORTED_LANGUAGES,
                   help="代码语言 (由调用方判断后显式传入, 不做自动嗅探)")
    p.add_argument("--input", required=True,
                   help="待分析的文件路径 / 目录路径; 传 - 表示从 stdin 读")
    p.add_argument("--format", default="json", choices=("json", "markdown"),
                   help="输出格式: json (AI 消费, 默认) / markdown (人阅读)")
    p.add_argument("--top", type=int, default=0,
                   help="只返回复杂度最高的 N 个函数; 0 = 全给")
    p.add_argument("--ccn-threshold", type=int, default=None,
                   help="覆盖圈复杂度阈值")
    p.add_argument("--cogc-threshold", type=int, default=None,
                   help="覆盖认知复杂度阈值")
    p.add_argument("--no-coupling", action="store_true",
                   help="跳过耦合度分析 (快)")
    return p.parse_args(argv)


def collect_thresholds(args):
    t = dict(THRESHOLDS)
    if args.ccn_threshold is not None:
        t["cyclomatic_complexity"] = args.ccn_threshold
    if args.cogc_threshold is not None:
        t["cognitive_complexity"] = args.cogc_threshold
    return t


def main(argv=None):
    args = parse_args(argv if argv is not None else sys.argv[1:])

    check_environment(args.lang)

    from languages import get_adapter

    adapter = get_adapter(args.lang)
    thresholds = collect_thresholds(args)

    try:
        result = adapter.analyze(
            target=args.input,
            thresholds=thresholds,
            skip_coupling=args.no_coupling,
            top_n=args.top,
        )
    except FileNotFoundError as exc:
        emit_error("TARGET_NOT_FOUND", "找不到待分析的目标: %s" % exc)
    except Exception as exc:  # noqa: BLE001 —— 兜底: 任何异常都要变成结构化错误
        emit_error(
            "ANALYSIS_FAILED",
            "分析过程中出错: %s: %s" % (type(exc).__name__, exc),
            hint="若怀疑是工具缺陷, 请把这段错误连同被分析的代码交给作者。",
        )

    result["analyzed_at"] = datetime.now().isoformat(timespec="seconds")
    result["thresholds"] = thresholds

    # ---- 判据链: JSON 与 Markdown 共用同一套判定 (见 report.py) ----
    from report import build_recommendation, evaluate

    unavailable = result.pop("_unavailable", [])
    evaluated = evaluate(result.get("functions") or [], thresholds)
    result["recommendation"] = build_recommendation(
        evaluated, result.get("coupling_graph") or {}, unavailable)

    if args.format == "markdown":
        from report import render_markdown
        print(render_markdown(result))
    else:
        print(json.dumps(result, ensure_ascii=False, indent=2))

    return 0


if __name__ == "__main__":
    sys.exit(main())
