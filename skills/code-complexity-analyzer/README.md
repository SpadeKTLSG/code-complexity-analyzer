# code-complexity-analyzer · Skill

**给 AI 用的代码复杂度评估能力包** —— 脚本算复杂度，AI 负责转述成一句人话。

## 使用场景

当你需要知道「**这段代码要不要重构**」时，使用此 Skill 可以：

- 用**毫秒级**速度拿到**圈复杂度 · 认知复杂度 · 耦合度**三维数据（而不是让 AI 逐行读代码）
- 得到**带位置**的结论（哪个文件 · 哪个函数 · 第几行 · 超了多少）
- 得到一行明确的「**是否推荐重构**」
- 支持 **Java 与 Python**（按语言分层，可扩展到更多语言）

## 使用方式

**触发词** —— 用户说「评估这段代码的复杂度」「这个函数要不要重构」「启用 code-complexity-analyzer」时。

**AI 侧的执行序列**：

```
① 判断语言 (java / python)
② python scripts\analyze.py --lang <语言> --input <目标> [--format markdown]
③ 读 JSON
④ 按 references\输出示例.md 的结构转述成人话
```

**要求：**

- **必须显式传 `--lang`** —— 不做自动嗅探（猜错比报错更糟）
- **目标可以是** 文件路径 / 目录路径 / `-`（stdin，贴代码时用）
- **不要自己读代码算复杂度** —— 那是本 Skill 存在的反面

## 输出物

1. **一份中文结论** —— 「是否推荐重构：是 / 否」+ 触发原因逐条 + 耦合度结论 + 不可评维度说明
2. **（可选）一份 Markdown 报告** —— `--format markdown` 时直接给人看

## 环境

| 项 | 要求 | 缺了会怎样 |
|---|---|---|
| Python | 3.8+ | 脚本跑不起来 |
| lizard / radon / pydeps | `pip install lizard radon pydeps` | 脚本打印安装命令并退出 |
| JDK | 21+（含 `jdeps`） | **仅影响 Java 侧耦合度** —— 该维度降级为「不可评」，其余照常 |

## 目录结构

```
code-complexity-analyzer/
├── SKILL.md          ← 主流程（触发条件 / 工作流 / 核心原则 / 输出物）
├── README.md         ← 本文件
├── references/
│   ├── 输出示例.md      ← ★ 正确输出 / 错误输出 / AI 转述示例
│   ├── 用法.md          ← 完整命令参考 · 参数说明 · 环境要求
│   ├── 指标白话版.md    ← 三个维度的通俗解释与阈值含义
│   └── 故障排查.md      ← 常见错误与处理方式
└── scripts/
    ├── analyze.py     ← 统一入口
    ├── report.py      ← 判据链 + Markdown 渲染
    ├── graph.py       ← 共享图算法（环检测 / 扇入扇出）
    ├── engines/       ← 引擎封装（lizard / radon / pydeps / jdeps）
    └── languages/     ← 语言适配层（python / java）
```

## 参考资料

- [`references/输出示例.md`](references/输出示例.md) - **★ 正确输出 / 错误输出示例** —— AI 该长什么样
- [`references/用法.md`](references/用法.md) - 完整命令参考 · 环境要求
- [`references/指标白话版.md`](references/指标白话版.md) - 三个维度的通俗解释
- [`references/故障排查.md`](references/故障排查.md) - 常见错误与处理

## 边界声明

**能做** —— 静态结构复杂度评估（分支多不多 · 嵌套深不深 · 依赖广不广）。

**不能做** —— ❌ 代码质量审计（命名 / 设计模式 / 安全）· ❌ 运行时性能分析 · ❌ 替代单元测试 · ❌ 自动改代码。

## 溯源

| 项 | 值 |
|---|---|
| 建立 | 2026-12-26 |
| 语言 | Java · Python（按语言分层，可扩展到更多语言） |
| 引擎 | `lizard`（CCN + CogC）· `radon`（Python MI）· `pydeps`（Python 耦合度）· `jdeps`（Java 耦合度） |
