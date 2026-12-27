# code-complexity-analyzer

[![English](https://img.shields.io/badge/English-blue)](README.md)
[![简体中文](https://img.shields.io/badge/%E7%AE%80%E4%BD%93%E4%B8%AD%E6%96%87-red)](README.zh-CN.md)

[![License](https://img.shields.io/badge/license-MIT-blue)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.8%2B-blue)](https://www.python.org/)
[![Java](https://img.shields.io/badge/java-21%2B-orange)](https://openjdk.org/)

度量圈复杂度、认知复杂度与耦合度 —— 然后回答一个问题：**这段代码该不该重构？**

## 目录

- [为什么需要它](#为什么需要它)
- [安装](#安装)
- [使用](#使用)
- [度量什么](#度量什么)
- [输出](#输出)
- [边界](#边界)
- [工作原理](#工作原理)
- [维护者](#维护者)
- [致谢](#致谢)
- [许可证](#许可证)

## 为什么需要它

问 AI「这个函数该不该重构」，它会花掉几千个 token 逐行读代码，然后给出一个**下次可能就不一样**的判断。

这个 Skill 反过来做：**脚本算指标，AI 只负责翻译成人话**。结果可复现、成本低、口径一致。

## 安装

### 前置依赖

| 项 | 版本 | 用途 |
|---|---|---|
| Python | 3.8+ | 跑分析脚本 |
| `lizard` | 任意 | 圈复杂度 + 认知复杂度（两种语言都要） |
| `radon` | 任意 | 可维护指数（仅 Python） |
| `pydeps` | 任意 | 耦合度分析（仅 Python） |
| JDK | 21+ | 耦合度分析（仅 Java） |

### 装依赖

```bash
pip install lizard radon pydeps
```

### 装 Skill

```bash
gh skill install SpadeKTLSG/code-complexity-analyzer --all
```

或把 `skills/code-complexity-analyzer/` 复制到你的 agent 的 skills 目录。

## 使用

Skill 由提问触发 —— 让 AI 评估复杂度，它会跑脚本并给出结论：

> **是否推荐重构：是**
>
> 扫了 6 个文件 9 个函数，**2 个函数该拆**。
>
> **`need_continue_sync`（alg_compute.py:21）** —— 认知复杂度 **24**（阈值 15）。
> - **嵌套太深**：三层状态判定，每层里又套自己的分支。
>
> **检出 9 处循环依赖** —— `infra.util.dao_mapper → infra.dao.device_persist → infra.util.dao_mapper`。

也可以直接跑脚本：

```bash
# 单文件
python skills/code-complexity-analyzer/scripts/analyze.py --lang java --input src/OrderService.java

# 整个目录（只返回最复杂的 10 个函数）
python skills/code-complexity-analyzer/scripts/analyze.py --lang python --input app/services --top 10

# 从 stdin 贴一段代码
cat snippet.java | python skills/code-complexity-analyzer/scripts/analyze.py --lang java --input -

# 人阅读的 Markdown 报告
python skills/code-complexity-analyzer/scripts/analyze.py --lang python --input app/ --format markdown
```

| 参数 | 默认 | 含义 |
|---|---|---|
| `--lang` | **必填** | `java` 或 `python` —— **必须显式传**，不做自动嗅探 |
| `--input` | **必填** | 文件路径 · 目录路径 · `-`（stdin） |
| `--format` | `json` | `json`（机器消费）/ `markdown`（人阅读） |
| `--top N` | `0`（全给） | 只返回最复杂的 N 个函数 |
| `--ccn-threshold N` | `15` | 覆盖圈复杂度阈值 |
| `--cogc-threshold N` | `15` | 覆盖认知复杂度阈值 |
| `--no-coupling` | 关 | 跳过耦合度分析（更快） |

**两种输出格式共用同一份判定实现** —— JSON 与 Markdown 不可能给出相反结论。

## 度量什么

| 维度 | 回答什么问题 | 怎么算 |
|---|---|---|
| **圈复杂度（CCN）** | 「**要写多少个测试用例**才敢放心？」 | 控制流图里的独立路径数 |
| **认知复杂度（CogC）** | 「**人读起来有多费劲**？」 | 阅读负担，按嵌套深度加权 |
| **耦合度** | 「**改一处会波及多远**？」 | 直接依赖数 · 扇入 · 扇出 · 循环依赖 |

两个复杂度指标用的是 `lizard` 的同一套实现，其认知复杂度扩展**按 [SonarSource 官方白皮书](https://www.sonarsource.com/docs/CognitiveComplexity.pdf)实现** —— 与 SonarQube、PMD 的数字**口径可比**。

判定规则是「**任一维度越线即触发**」—— **绝不算加权总分**。三个维度量纲不同，加权求和会造出一个「看起来精确、实则无意义」的数字。

### 阈值

| 指标 | 默认 | 依据 |
|---|---|---|
| 圈复杂度 | 15 | 与 `lizard` / SonarQube 的默认告警线一致 |
| 认知复杂度 | 15 | 与 SonarSource / PMD `CognitiveComplexity` 的默认值一致 |
| 函数行数（NLOC） | 60 | 单函数去注释行数 |
| 直接依赖数 | 12 | 一个文件直接引了多少个内部模块 |
| 扇入 | 10 | 有多少个模块依赖它 |
| 扇出 | 10 | 它依赖了多少个模块 |

阈值的**唯一可写源** = `scripts/analyze.py` 内的 `THRESHOLDS` 常量。

## 输出

JSON 契约稳定且可被机器解析：

```json
{
  "schema_version": "1.0",
  "ok": true,
  "language": "python",
  "summary": {
    "file_count": 6,
    "function_count": 9,
    "max_ccn": 13,
    "max_cognitive": 24,
    "worst_offender": "need_continue_sync"
  },
  "functions": [
    {
      "name": "need_continue_sync",
      "file": "alg_compute.py",
      "start_line": 21,
      "cyclomatic_complexity": 13,
      "cognitive_complexity": 24,
      "nloc": 28,
      "coupling": { "import_count": 2, "fan_in": 1, "fan_out": 2, "in_cycle": false }
    }
  ],
  "coupling_graph": { "nodes": [], "edges": [], "cycles": [] },
  "recommendation": {
    "refactor_recommended": true,
    "verdict": "是",
    "reasons": ["need_continue_sync（alg_compute.py:21）认知复杂度 24，超过阈值 15 —— 嵌套过深 —— 建议用卫语句/提前返回压平嵌套"],
    "unavailable_dimensions": []
  }
}
```

**每个维度恒定存在。** 测不出来的指标是 `null`，并列进 `unavailable_dimensions` —— **绝不静默填 0**。

> **测不出来的维度 ≠ 测过合格的维度。**
> `unavailable_dimensions` 非空 = 那个维度**根本没测**。

## 边界

**能做** —— 静态结构复杂度：分支多少 · 嵌套多深 · 牵连多广。

**不能做** —— ❌ 代码质量审计（命名 / 设计模式 / 安全）· ❌ 运行时性能分析 · ❌ 替代单元测试 · ❌ 自动改代码。

**Java 侧的耦合度需要已编译的 class 文件** —— `jdeps` 读的是 `.class`，所以要先编译项目（`mvn -q compile` / `gradlew classes`）。没有 class 文件时，耦合度维度报「不可评」，复杂度两个维度照常出。

## 工作原理

```
analyze.py                    统一入口（语言分流 · 阈值 · 出报告）
├── languages/                每种语言一个适配层
│   ├── python_adapter.py     lizard + radon + pydeps
│   └── java_adapter.py       lizard + jdeps
├── engines/                  三方库的薄封装
│   ├── lizard_engine.py      圈复杂度 + 认知复杂度
│   ├── radon_engine.py       可维护指数
│   ├── pydeps_engine.py      Python 依赖图
│   └── jdeps_engine.py       Java 依赖图
├── graph.py                  共享图算法（环检测 · 扇入扇出）
└── report.py                 判据链 + Markdown 渲染
```

两种语言各自产边，但**环检测与度数计算走同一份共享代码** —— 所以两种语言不可能算出互相矛盾的结果。

**依赖图在分析前先归一化。** 原始依赖输出里混着会让数字失真的噪音：同一个文件被注册成两个模块名、仅仅因为导入了子模块（会连带加载父包）而产生的边、还有合成出来的入口节点。这三类都被剔除，之后再拿独立的真值来源对账。

## 维护者

个人项目。已知问题清单见 open issues。

**暂不接受外部 Pull Request。** Issue 与建议欢迎。

## 致谢

- [lizard](https://github.com/terryyin/lizard) —— 圈复杂度与认知复杂度（MIT）
- [radon](https://github.com/rubik/radon) —— 可维护指数（MIT）
- [pydeps](https://github.com/rpm1989/pydeps) —— Python 依赖分析（BSD）
- [SonarSource](https://www.sonarsource.com/docs/CognitiveComplexity.pdf) —— 本工具认知复杂度口径所依据的白皮书
- [Lizard](https://github.com/terryyin/lizard) 以 MIT 许可证分发

## 许可证

[MIT](LICENSE) —— 版权所有 (c) 2026 SpadeKTLSG。
