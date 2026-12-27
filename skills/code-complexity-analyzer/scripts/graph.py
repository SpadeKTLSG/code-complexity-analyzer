#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
共享图算法层 —— 循环依赖检测 + 扇入扇出统计

★ 为什么单独一层 —— Python 侧靠 pydeps 产边, Java 侧靠 jdeps 产边,
  但「怎么从边算出环和度数」是同一件事 —— 共用一份代码, 免得两边算出不同结果。

术语:
    节点 = 模块 (Python) / 类或包 (Java)
    边   = A 依赖 B (A -> B)
    扇入 (fan-in)  = 有多少个节点依赖我
    扇出 (fan-out) = 我依赖多少个节点
"""

from collections import defaultdict


def find_cycles(edges, max_cycles=50):
    """
    检测有向图中的环 (循环依赖)。

    用迭代式 DFS (Tarjan 思路的简化版), 不用递归 —— 避免深图触发 RecursionError。
    返回: [[节点A, 节点B, ..., 节点A], ...]  每个环的首尾节点相同
    """
    graph = defaultdict(list)
    for src, dst in edges:
        graph[src].append(dst)

    WHITE, GRAY, BLACK = 0, 1, 2
    color = defaultdict(lambda: WHITE)
    cycles = []
    seen_signatures = set()

    for start in list(graph.keys()):
        if color[start] != WHITE:
            continue
        # 栈帧: (节点, 下一个要访问的邻居下标, 到起点前的路径)
        stack = [(start, 0, [start])]
        color[start] = GRAY
        while stack:
            node, idx, path = stack[-1]
            neighbors = graph.get(node, [])
            if idx >= len(neighbors):
                color[node] = BLACK
                stack.pop()
                continue
            stack[-1] = (node, idx + 1, path)
            nxt = neighbors[idx]
            if nxt == start:
                # 找到一个环 —— 规范化后去重 (同一个环从不同起点会重复发现)
                signature = tuple(sorted(set(path)))
                if signature not in seen_signatures:
                    seen_signatures.add(signature)
                    cycles.append(list(path) + [start])
                    if len(cycles) >= max_cycles:
                        return cycles
            elif color[nxt] == GRAY:
                # 遇到灰色节点 —— 说明有环, 截取路径中的一段
                if nxt in path:
                    cycle = path[path.index(nxt):]
                    signature = tuple(sorted(set(cycle)))
                    if signature not in seen_signatures:
                        seen_signatures.add(signature)
                        cycles.append(list(cycle) + [nxt])
                        if len(cycles) >= max_cycles:
                            return cycles
            elif color[nxt] == WHITE:
                color[nxt] = GRAY
                stack.append((nxt, 0, path + [nxt]))

    return cycles


def compute_degrees(edges):
    """
    计算扇入 / 扇出。

    返回: {节点: {"fan_in": int, "fan_out": int}}
    ★ 只统计「出现在边里」的节点 —— 孤立方块没有耦合可言。
    """
    fan_in = defaultdict(int)
    fan_out = defaultdict(int)
    seen = set()

    for src, dst in edges:
        seen.add(src)
        seen.add(dst)
        fan_out[src] += 1
        fan_in[dst] += 1

    return {n: {"fan_in": fan_in[n], "fan_out": fan_out[n]} for n in seen}


def nodes_in_cycles(cycles):
    """返回参与循环依赖的节点集合。"""
    result = set()
    for cycle in cycles:
        result.update(cycle)
    return result
