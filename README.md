# code-complexity-analyzer

[![English](https://img.shields.io/badge/English-blue)](README.md)
[![简体中文](https://img.shields.io/badge/%E7%AE%80%E4%BD%93%E4%B8%AD%E6%96%87-red)](README.zh-CN.md)

[![License](https://img.shields.io/badge/license-MIT-blue)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.8%2B-blue)](https://www.python.org/)
[![Java](https://img.shields.io/badge/java-21%2B-orange)](https://openjdk.org/)

Measure cyclomatic complexity, cognitive complexity, and coupling — then answer: should this be refactored?

## Table of Contents

- [Why](#why)
- [Install](#install)
- [Usage](#usage)
- [What It Measures](#what-it-measures)
- [Output](#output)
- [Limitations](#limitations)
- [How It Works](#how-it-works)
- [Maintainer](#maintainer)
- [Acknowledgements](#acknowledgements)
- [License](#license)

## Why

Ask an AI "should I refactor this function?" and the answer burns thousands of tokens reading the code line by line, then guesses at a verdict that may differ next time.

This skill does the opposite: **a script computes the metrics, the AI only translates them into a sentence.** The result is reproducible, cheap, and consistent.

## Install

### Prerequisites

| Requirement | Version | Needed for |
|---|---|---|
| Python | 3.8+ | Running the analyzer |
| `lizard` | any | Cyclomatic + cognitive complexity (both languages) |
| `radon` | any | Maintainability index (Python only) |
| `pydeps` | any | Coupling analysis (Python only) |
| JDK | 21+ | Coupling analysis (Java only) |

### Install dependencies

```bash
pip install lizard radon pydeps
```

### Install the skill

```bash
gh skill install SpadeKTLSG/code-complexity-analyzer --all
```

Or copy `skills/code-complexity-analyzer/` into your agent's skills directory.

## Usage

The skill is invoked by asking your AI assistant to evaluate complexity. It runs the analyzer and reports the verdict:

> **Should this be refactored: yes**
>
> Scanned 6 files, 9 functions. **2 functions should be split.**
>
> **`need_continue_sync` (alg_compute.py:21)** — cognitive complexity **24** (threshold 15).
> - **Too deeply nested**: three levels of state checks, each with its own nested branches.
>
> **9 circular dependencies detected** — `infra.util.dao_mapper → infra.dao.device_persist → infra.util.dao_mapper`.

You can also run the analyzer directly:

```bash
# Single file
python skills/code-complexity-analyzer/scripts/analyze.py --lang java --input src/OrderService.java

# Whole directory (top 10 most complex functions)
python skills/code-complexity-analyzer/scripts/analyze.py --lang python --input app/services --top 10

# Paste a snippet via stdin
cat snippet.java | python skills/code-complexity-analyzer/scripts/analyze.py --lang java --input -

# Human-readable Markdown report
python skills/code-complexity-analyzer/scripts/analyze.py --lang python --input app/ --format markdown
```

| Option | Default | Meaning |
|---|---|---|
| `--lang` | *required* | `java` or `python` — always passed explicitly, never auto-detected |
| `--input` | *required* | File path, directory path, or `-` for stdin |
| `--format` | `json` | `json` for machines, `markdown` for humans |
| `--top N` | `0` (all) | Return only the N most complex functions |
| `--ccn-threshold N` | `15` | Override the cyclomatic complexity threshold |
| `--cogc-threshold N` | `15` | Override the cognitive complexity threshold |
| `--no-coupling` | off | Skip coupling analysis (faster) |

Both output formats share one implementation of the decision logic — JSON and Markdown can never disagree.

## What It Measures

| Dimension | The question it answers | How it is computed |
|---|---|---|
| **Cyclomatic complexity (CCN)** | "How many test cases do I need to feel safe?" | Number of independent paths through the control flow |
| **Cognitive complexity (CogC)** | "How hard is this to read?" | Reading burden, weighted by nesting depth |
| **Coupling** | "How far does a change here spread?" | Direct dependencies, fan-in, fan-out, circular dependencies |

Both complexity metrics use the same implementation as `lizard`, whose cognitive complexity extension follows the official [SonarSource whitepaper](https://www.sonarsource.com/docs/CognitiveComplexity.pdf) — so the numbers are comparable with SonarQube and PMD.

The decision rule is **"any dimension over threshold triggers a recommendation"** — never a weighted total score. The three dimensions have different units, so summing them would produce a number that looks precise and means nothing.

### Thresholds

| Metric | Default | Reading |
|---|---|---|
| Cyclomatic complexity | 15 | Matches the `lizard` and SonarQube default warning level |
| Cognitive complexity | 15 | Matches the SonarSource and PMD `CognitiveComplexity` default |
| Function length (NLOC) | 60 | Non-comment lines per function |
| Direct dependencies | 12 | Internal modules imported by one file |
| Fan-in | 10 | Modules that depend on this one |
| Fan-out | 10 | Modules this one depends on |

Thresholds live in a single place: the `THRESHOLDS` constant in `scripts/analyze.py`.

## Output

The JSON contract is stable and machine-readable:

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

**Every dimension is always present.** A metric that could not be measured is `null` and listed in `unavailable_dimensions` — it is never silently reported as zero.

> **A dimension that could not be measured is not a dimension that passed.**
> If `unavailable_dimensions` is non-empty, that dimension was never tested.

## Limitations

**Good for** — static structural complexity: how many branches, how deeply nested, how widely connected.

**Not for** — code quality audits (naming, design patterns, security) · runtime performance analysis · replacing unit tests · automatically changing code.

**Java coupling needs compiled classes.** `jdeps` reads `.class` files, so the project must be compiled first (`mvn -q compile` / `gradlew classes`). Without them, the coupling dimension is reported as unavailable while the complexity metrics still come through.

## How It Works

```
analyze.py                    unified entry point (language routing, thresholds, report)
├── languages/                one adapter per language
│   ├── python_adapter.py     lizard + radon + pydeps
│   └── java_adapter.py       lizard + jdeps
├── engines/                  thin wrappers around third-party libraries
│   ├── lizard_engine.py      cyclomatic + cognitive complexity
│   ├── radon_engine.py       maintainability index
│   ├── pydeps_engine.py      Python dependency graph
│   └── jdeps_engine.py       Java dependency graph
├── graph.py                  shared graph algorithms (cycle detection, fan-in/fan-out)
└── report.py                 decision logic + Markdown rendering
```

Both languages produce edges in their own way, but **cycle detection and degree computation run through the same shared code** — so the two languages can never produce contradictory results.

**Dependency graphs are normalized before analysis.** Raw dependency output contains noise that would distort the numbers: the same file registered under two module names, edges created merely by importing a submodule (which loads its parent package), and synthetic entry nodes. All three are removed, then the graph is checked against an independent source of truth.

## Maintainer

Personal project. See the open issues for the full list of known problems.

**External pull requests are not accepted at this time.** Issues and suggestions are welcome.

## Acknowledgements

- [lizard](https://github.com/terryyin/lizard) — cyclomatic and cognitive complexity (MIT)
- [radon](https://github.com/rubik/radon) — maintainability index (MIT)
- [pydeps](https://github.com/rpm1989/pydeps) — Python dependency analysis (BSD)
- [SonarSource](https://www.sonarsource.com/docs/CognitiveComplexity.pdf) — the cognitive complexity whitepaper this tool's methodology follows
- [Lizard](https://github.com/terryyin/lizard) is distributed under the MIT license

## License

[MIT](LICENSE) — Copyright (c) 2026 SpadeKTLSG.
