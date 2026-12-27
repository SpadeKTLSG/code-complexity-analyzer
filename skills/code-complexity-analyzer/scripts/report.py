#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
报告渲染层 —— 判据链 + Markdown 报告 (人阅读)

★ 判据链的唯一实现在这里 —— JSON 与 Markdown 两种格式共用同一套判定,
  避免「JSON 说该重构、Markdown 说不用」这种分裂。

判据原则: 任一维度越线即触发, 不做加权总分 (量纲不同, 加权求和会造出
一个「看起来精确、实则无意义」的数字)。
"""


def evaluate(functions, thresholds):
    """
    对每个函数逐条判定哪些指标越线。

    返回: [(函数 dict, [触发项 dict, ...]), ...]
    """
    results = []
    for fn in functions:
        exceeded = []
        for metric in ("cyclomatic_complexity", "cognitive_complexity", "nloc"):
            value = fn.get(metric)
            limit = thresholds.get(metric)
            if value is None or limit is None:
                continue
            if value > limit:
                exceeded.append({
                    "metric": metric,
                    "value": value,
                    "threshold": limit,
                })

        coupling = fn.get("coupling") or {}
        for metric, label in (("import_count", "直接依赖数"),
                              ("fan_in", "扇入"),
                              ("fan_out", "扇出")):
            value = coupling.get(metric)
            limit = thresholds.get(metric)
            if value is None or limit is None:
                continue
            if value > limit:
                exceeded.append({
                    "metric": metric,
                    "value": value,
                    "threshold": limit,
                    "label": label,
                })

        if coupling.get("in_cycle"):
            exceeded.append({
                "metric": "in_cycle",
                "value": True,
                "threshold": None,
                "label": "处于循环依赖中",
            })

        results.append((fn, exceeded))
    return results


METRIC_LABELS = {
    "cyclomatic_complexity": "圈复杂度",
    "cognitive_complexity": "认知复杂度",
    "nloc": "函数行数",
    "import_count": "直接依赖数",
    "fan_in": "扇入",
    "fan_out": "扇出",
    "in_cycle": "循环依赖",
}

HINTS = {
    "cyclomatic_complexity": "分支过多 —— 建议把决策拆成独立方法/函数",
    "cognitive_complexity": "嵌套过深 —— 建议用卫语句/提前返回压平嵌套",
    "nloc": "函数太长 —— 建议按职责拆成几个小函数",
    "import_count": "直接依赖过多 —— 建议检查是不是职责不聚焦",
    "fan_in": "被太多模块依赖 —— 建议确认它是不是该放在更通用的层",
    "fan_out": "依赖太多模块 —— 建议检查是不是职责不聚焦",
    "in_cycle": "处于循环依赖中 —— 建议先解耦, 否则改一处会连带多处",
}


def build_recommendation(evaluated, coupling_summary, unavailable):
    """
    产出重构建议。

    evaluated       —— evaluate() 的结果
    coupling_summary —— 全局耦合图摘要 (含 cycles)
    unavailable     —— 不可评的维度列表 [{"dimension": "...", "reason": "..."}]
    """
    triggered = [(fn, ex) for fn, ex in evaluated if ex]
    reasons = []

    for fn, exceeded in triggered:
        name = fn.get("name", "?")
        where = fn.get("file", "?")
        line = fn.get("start_line")
        loc = "%s:%s" % (where, line) if line else where
        for item in exceeded:
            metric = item["metric"]
            label = item.get("label") or METRIC_LABELS.get(metric, metric)
            if metric == "in_cycle":
                reasons.append("%s（%s）%s" % (name, loc, label))
            else:
                reasons.append("%s（%s）%s %s，超过阈值 %s —— %s" % (
                    name, loc, label, item["value"], item["threshold"],
                    HINTS.get(metric, "")))

    cycles = (coupling_summary or {}).get("cycles") or []
    for cycle in cycles[:10]:
        reasons.append("循环依赖: %s" % " → ".join(cycle))

    if triggered or cycles:
        verdict = "是"
        summary = "%d 个函数触发重构建议" % len(triggered)
        if cycles:
            summary += " · %d 处循环依赖" % len(cycles)
    else:
        verdict = "否"
        summary = "未发现超过阈值的复杂度项"

    for item in unavailable:
        summary += "（%s 维度不可评）" % item.get("dimension", "?")

    return {
        "refactor_recommended": bool(triggered or cycles),
        "verdict": verdict,
        "summary": summary,
        "reasons": reasons,
        "unavailable_dimensions": unavailable,
    }


def render_markdown(result):
    """渲染人阅读的 Markdown 报告。"""
    lines = []
    add = lines.append

    add("# 代码复杂度评估报告")
    add("")
    add("| 项 | 值 |")
    add("|---|---|")
    add("| 语言 | %s |" % result.get("language", "?"))
    add("| 目标 | `%s` |" % result.get("target", "?"))
    add("| 分析时间 | %s |" % result.get("analyzed_at", "?"))

    summary = result.get("summary") or {}
    add("| 文件数 | %s |" % summary.get("file_count", 0))
    add("| 函数数 | %s |" % summary.get("function_count", 0))
    add("| 总行数（去注释） | %s |" % summary.get("total_nloc", 0))
    add("| 最高圈复杂度 | %s |" % summary.get("max_ccn", 0))
    add("| 最高认知复杂度 | %s |" % summary.get("max_cognitive", 0))
    add("")

    thresholds = result.get("thresholds") or {}
    if thresholds:
        add("**判定阈值** —— 圈复杂度 %s · 认知复杂度 %s · 函数行数 %s · 依赖数 %s · 扇入 %s · 扇出 %s"
            % (thresholds.get("cyclomatic_complexity"),
               thresholds.get("cognitive_complexity"),
               thresholds.get("nloc"),
               thresholds.get("import_count"),
               thresholds.get("fan_in"),
               thresholds.get("fan_out")))
        add("")

    functions = result.get("functions") or []
    if functions:
        add("## 函数明细")
        add("")
        add("| 函数 | 位置 | 圈复杂度 | 认知复杂度 | 行数 | 依赖数 | 判定 |")
        add("|---|---|---|---|---|---|---|")
        evaluated = evaluate(functions, thresholds)
        for fn, exceeded in evaluated:
            coupling = fn.get("coupling") or {}
            deps = coupling.get("import_count")
            mark = "⚠️ 越线" if exceeded else "✅ 正常"
            add("| `%s` | %s:%s | %s | %s | %s | %s | %s |" % (
                fn.get("name", "?"),
                fn.get("file", "?"),
                fn.get("start_line", "?"),
                fn.get("cyclomatic_complexity", "—"),
                fn.get("cognitive_complexity", "—"),
                fn.get("nloc", "—"),
                deps if deps is not None else "—",
                mark))
        add("")

    coupling_graph = result.get("coupling_graph") or {}
    cycles = coupling_graph.get("cycles") or []
    if cycles:
        add("## 循环依赖")
        add("")
        for cycle in cycles:
            add("- %s" % " → ".join(cycle))
        add("")

    recommendation = result.get("recommendation") or {}
    add("## 重构建议")
    add("")
    reasons = recommendation.get("reasons") or []
    if reasons:
        for reason in reasons:
            add("- %s" % reason)
    else:
        add("未发现超过阈值的复杂度项。")
    add("")
    add("> **是否推荐重构: %s**" % recommendation.get("verdict", "?"))
    add(">")
    add("> %s" % recommendation.get("summary", ""))

    unavailable = recommendation.get("unavailable_dimensions") or []
    if unavailable:
        add("")
        add("**不可评的维度**")
        add("")
        for item in unavailable:
            add("- **%s** —— %s" % (item.get("dimension", "?"), item.get("reason", "")))

    return "\n".join(lines)
