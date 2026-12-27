---
name: code-complexity-analyzer
description: 评估代码的圈复杂度 / 认知复杂度 / 耦合度，给出「是否推荐重构」的结论与触发原因。支持 Java 与 Python（可扩展到更多语言）。当用户说「评估这段代码的复杂度」「这个函数要不要重构」「代码太复杂了吗」「启用 code-complexity-analyzer」时使用。
---

# code-complexity-analyzer

**用脚本算复杂度，AI 只负责转述成一句人话。**

## 触发条件

用户表达的是「**评估一下这段代码的复杂度**」「**这个函数要不要重构**」「**代码是不是太复杂了**」「**启用 code-complexity-analyzer Skill**」这类意图。

**示例输入：**

- 「用 code-complexity-analyzer 看看这个文件要不要重构」
- 「启用 code-complexity-analyzer Skill，评估这段 Java」
- 「这个方法复杂度超了吗」
- 「帮我扫一下 src 目录，找出最该重构的函数」

## 核心工作流程

```
① 判断语言 (java / python) → ② 跑脚本 → ③ 读 JSON → ④ 转述成人话 + 给结论
```

| # | 环节 | 动作 | 谁执行 |
|---|---|---|---|
| **①** | 判断语言 | 看代码特征 —— `.java` → java；`.py` → python。**不确定就问用户，不要猜** | AI |
| **②** | 跑脚本 | `python scripts/analyze.py --lang <语言> --input <目标>` | **脚本** |
| **③** | 读结果 | 读 JSON 的 `summary` / `functions` / `coupling_graph` / `recommendation` | AI |
| **④** | 转述 | **用中文讲清「哪里复杂、为什么该重构、怎么改」** | AI |

> **★ 绝对不要自己读代码算复杂度** —— 那是本工具存在的反面。逐行读代码的 token 消耗随代码量线性增长，且每次判断可能不同。

## 脚本用法

```powershell
# 单文件
python scripts\analyze.py --lang java --input src\OrderService.java

# 整个目录 (只返回最复杂的 10 个函数)
python scripts\analyze.py --lang python --input app\ --top 10

# 贴一段代码 (从 stdin 读)
Get-Content -Raw foo.py | python scripts\analyze.py --lang python --input -

# 人阅读的 Markdown 报告
python scripts\analyze.py --lang java --input src\ --format markdown

# 跳过耦合度 (快)
python scripts\analyze.py --lang java --input src\ --no-coupling
```

| 参数 | 说明 |
|---|---|
| `--lang` | **必填** —— `java` / `python` |
| `--input` | **必填** —— 文件路径 / 目录路径 / `-`（stdin） |
| `--format` | `json`（默认，AI 消费）/ `markdown`（人阅读） |
| `--top N` | 只返回最复杂的 N 个函数（默认全给） |
| `--ccn-threshold N` | 覆盖圈复杂度阈值 |
| `--cogc-threshold N` | 覆盖认知复杂度阈值 |
| `--no-coupling` | 跳过耦合度分析 |

## 核心原则

- **★ 脚本算，AI 只转述** —— 不自己读代码算复杂度。
- **★ 结论必须带位置** —— 引用「文件名:行号 + 函数名」，让用户能直接跳过去。
- **★ 「不可评」不是「没问题」** —— JSON 里 `null` 的维度是**没测成**，不是**测了合格**。转述时要说清哪个维度没测、为什么。
- **★ 逐条列触发原因** —— 不要只说「建议重构」，要说清「圈复杂度 18 超了 15」。
- **★ 不改代码** —— 只给建议。改不改是用户的决策权。
- **★ 环境缺失直接说** —— 脚本会打印明确的缺什么 + 怎么装。**照着转述给用户，不要自己想办法绕过。**

## 输出物

**一份中文结论**，结构固定：

1. **一句话结论** —— 「**是否推荐重构：是 / 否**」+ 原因概述
2. **最该关注的函数** —— 按复杂度排序，带「文件:行号 + 函数名 + 圈复杂度 + 认知复杂度」
3. **触发原因逐条列** —— 哪个指标、超了多少、建议怎么改
4. **耦合度结论** —— 循环依赖 / 扇入扇出（不可评时明说）
5. **不可评的维度**（若有）—— 哪个维度没测成、为什么、怎么补上

> **完整示例见 [`references/输出示例.md`](references/输出示例.md) —— 含「正确输出」与「错误输出」两种。**

## 参考资料

详细规则和模板请查看 references 目录下的文档：

- [`references/输出示例.md`](references/输出示例.md) - **★ 正确输出 / 错误输出示例** —— AI 该长什么样、怎么转述
- [`references/用法.md`](references/用法.md) - 完整命令参考 · 参数说明 · 环境要求与安装
- [`references/指标白话版.md`](references/指标白话版.md) - 圈复杂度 / 认知复杂度 / 耦合度的通俗解释与阈值含义
- [`references/故障排查.md`](references/故障排查.md) - 常见错误与处理方式
