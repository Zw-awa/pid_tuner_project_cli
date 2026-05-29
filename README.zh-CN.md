# pid_tuner_project_cli

[English](./README.md) | [简体中文](./README.zh-CN.md) | [繁體中文](./README.zh-TW.md)

[![Python](https://img.shields.io/badge/Python-3.10%2B-blue.svg)](https://www.python.org/)
[![License](https://img.shields.io/badge/License-MIT-green.svg)](./LICENSE)
[![Status](https://img.shields.io/badge/Status-Alpha-orange.svg)](#)
[![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20macOS%20%7C%20Linux-black.svg)](#支持的平台)

pid_tuner_project_cli 是一个以 workspace 为核心的 PID 调参命令行工具，覆盖参数配置、trace 管理、性能分析、调参 proposal、session 编排、串口设备交互、贝叶斯优化运行和结果导出。

它适合希望把调参流程做得更清晰、更可复现、更便于自动化的工程师和开发者。

## 为什么选择这个项目？

- 以 workspace 为中心：profile、trace、proposal、session、report 都有统一落盘结构
- 默认更安全：关键写操作支持 `--dry-run`
- 方便自动化：高价值命令支持 `--json`
- 可渐进使用：默认先用 heuristic 后端，需要时再启用 LLM
- 支持优化工作流：可运行 `bayes_only` / `bayes_llm`，并用实时 `matplotlib` 查看搜索过程
- 面向设备实验：内置串口探测、监听、采样和 PID 下发能力

## Quick Start

```bash
python -m pip install -e .
pid_tuner_project_cli workspace init
pid_tuner_project_cli trace simulate --profile speed --count 1
pid_tuner_project_cli trace list
pid_tuner_project_cli tune propose <trace-id>
pid_tuner_project_cli tune apply <proposal-id> --dry-run
pid_tuner_project_cli optimize run --profile speed --mode bayes_only --iterations 8
```

如果你需要 LLM 和串口功能：

```bash
python -m pip install -e ".[llm,device]"
```

## 支持的平台

| 平台 | 状态 | 说明 |
| --- | --- | --- |
| Windows | 支持 | 串口通常使用 `COM3` 这类端口名 |
| macOS | 支持 | 串口通常使用 `/dev/cu.usbserial-*` |
| Linux | 支持 | 串口通常使用 `/dev/ttyUSB0` 或 `/dev/ttyACM0` |

核心功能只要求 Python 3.10+。

串口功能依赖 `pyserial`。

LLM proposal 功能和 `bayes_llm` 优化模式依赖 `openai` 包和兼容的 API key。

## 什么时候适合使用？

当你需要下面这些能力时，这个项目会比较合适：

- 用结构化 workspace 管理 PID 调参过程，而不是零散脚本和文件
- 先分析 trace，再决定是否改 PID 参数
- 同时支持仿真、CSV 导入和串口采样三类输入
- 支持带实时可视化的贝叶斯优化，并将产物归档到 output 目录
- 在自动化脚本里获取稳定的 JSON 输出
- 用 session 的方式反复迭代，而不是手工记参数历史

## pid_tuner_project_cli 的关键特性

- workspace 管理
- 预置 PID profile
- trace 导入、仿真、浏览和分析
- 默认启发式调参 proposal
- 可选 LLM proposal backend
- 贝叶斯优化模式：`bayes_only`、`bayes_llm`
- 优化过程实时 `matplotlib` 监看
- 每个 run 都会产出 `output/<run-id>` 工件包：JSON、HTML、PNG、CSV
- 多轮 tuning session
- 串口设备命令：`probe`、`monitor`、`capture`、`send-pid`
- `--json` 机器可读输出
- `--dry-run` 安全预览
- C 参数导出

## 你可以用它做什么？

- 初始化一个新的调参工作区
- 查看或创建 PID profile
- 先用仿真验证调参流程
- 导入实测 CSV 数据并分析控制效果
- 生成 proposal 并预览串口指令
- 运行实时优化任务并回看完整工件包
- 启动多轮 session 进行迭代调参
- 从串口设备抓取 trace
- 将参数导出为嵌入式 C 宏或结构体

## 它是怎么工作的？

1. 初始化 workspace。
2. 选择一个 profile，里面包含初始 PID、参数边界和目标指标。
3. 通过导入 CSV、仿真或串口采样生成 trace。
4. 对 trace 做指标分析。
5. 使用 heuristic 或 LLM backend 生成调参 proposal。
6. 当你需要多轮探索时，运行 `optimize` 做实时贝叶斯搜索。
7. 审查 proposal，按需应用到 profile 或设备。
8. 把 trace、proposal、session、optimization run、report 全部保存下来，便于追踪和复现。

## 项目结构

```text
project-root/
├── docs/                    # 架构说明、示例和路线图
├── examples/                # 预留给未来示例文件和演示资源
├── src/
│   └── pid_tuner_project_cli/
│       ├── adapters/        # 串口和 LLM 等外部集成
│       ├── core/            # 领域模型、分析、协议、仿真、workspace
│       ├── services/        # trace、tune、session、report 等流程编排
│       ├── cli.py           # CLI 入口与命令分发
│       └── output.py        # 终端输出和 JSON 输出
├── tests/                   # subprocess 和领域测试
├── pyproject.toml
├── README.md
└── README.zh-CN.md
```

## 命令分组

| 命令组 | 作用 |
| --- | --- |
| `workspace` | 初始化、查看和诊断 workspace |
| `profile` | 列出、查看和创建 PID profile |
| `trace` | 导入、仿真、列出和查看 trace |
| `analyze` | 分析已保存 trace 或原始 CSV |
| `tune` | 生成、查看和应用 proposal |
| `session` | 执行可复现的多步调参流程 |
| `optimize` | 运行带实时监看的贝叶斯优化并输出完整工件 |
| `device` | 探测串口、监听消息、采样 trace、发送 PID |
| `report` | 汇总 trace/session 并导出 C 代码 |

## Demo

从仿真开始的一条典型流程：

```bash
pid_tuner_project_cli workspace init
pid_tuner_project_cli trace simulate --profile speed --count 1
pid_tuner_project_cli trace list
pid_tuner_project_cli analyze trace <trace-id>
pid_tuner_project_cli tune propose <trace-id>
pid_tuner_project_cli tune apply <proposal-id> --dry-run
```

自动化友好的 JSON 流程：

```bash
pid_tuner_project_cli --json workspace status
pid_tuner_project_cli --json analyze trace <trace-id>
pid_tuner_project_cli --json tune propose <trace-id>
```

优化流程示例：

```bash
pid_tuner_project_cli workspace init
pid_tuner_project_cli optimize run --profile speed --mode bayes_only --strategy standard_bo --iterations 12
pid_tuner_project_cli optimize run --profile speed --mode bayes_llm --strategy digit_hierarchical --iterations 12
pid_tuner_project_cli optimize list
pid_tuner_project_cli optimize show <run-id>
```

## Installation & Usage

### 基础安装

```bash
python -m pip install -e .
```

### 可选依赖

```bash
python -m pip install -e ".[llm]"
python -m pip install -e ".[device]"
python -m pip install -e ".[llm,device]"
```

### 直接从源码运行

PowerShell:

```powershell
$env:PYTHONPATH = "src"
python -m pid_tuner_project_cli --help
```

Bash:

```bash
export PYTHONPATH=src
python -m pid_tuner_project_cli --help
```

### 常用命令

初始化 workspace：

```bash
pid_tuner_project_cli workspace init
pid_tuner_project_cli workspace status
```

仿真并分析：

```bash
pid_tuner_project_cli trace simulate --profile speed --count 1
pid_tuner_project_cli analyze trace <trace-id>
```

生成 proposal：

```bash
pid_tuner_project_cli tune propose <trace-id>
pid_tuner_project_cli tune show <proposal-id>
```

运行 session：

```bash
pid_tuner_project_cli session start --profile speed --source simulate
pid_tuner_project_cli session iterate <session-id> --cycles 3 --apply
```

运行贝叶斯优化：

```bash
pid_tuner_project_cli optimize run --profile speed --mode bayes_only --iterations 12
pid_tuner_project_cli optimize run --profile speed --mode bayes_llm --strategy digit_hierarchical --iterations 12
pid_tuner_project_cli optimize list
```

连接设备：

```bash
pid_tuner_project_cli device probe --port COM3
pid_tuner_project_cli device monitor --port COM3 --seconds 5
pid_tuner_project_cli device capture --port COM3 --profile speed --duration 10
pid_tuner_project_cli device send-pid --profile speed --dry-run
```

启用 LLM backend：

PowerShell:

```powershell
$env:DEEPSEEK_API_KEY = "your_key"
pid_tuner_project_cli tune propose <trace-id> --backend llm
```

Bash:

```bash
export DEEPSEEK_API_KEY="your_key"
pid_tuner_project_cli tune propose <trace-id> --backend llm
pid_tuner_project_cli optimize run --profile speed --mode bayes_llm --iterations 12
```

## 优化输出目录

每次 `optimize run` 都会把产物写到：

```text
.pid_tuner_project_cli-workspace/output/<run-id>/
```

典型内容包括：

- `dashboard.json`：图表数据、trial 历史、GP 切片数据
- `report.html`：独立可打开的报告页
- `summary.json`：最佳 PID、最佳分数和运行摘要
- `trials.json`：完整试验记录表
- `live_snapshot.png`：最新实时图快照
- `trace_001.csv`、`trace_002.csv` 等：每轮候选参数的响应数据

默认情况下，`optimize run` 会打开一个实时 `matplotlib` 窗口。如果在无界面环境下运行，可以加 `--live-view none`。

## 补充说明

- 默认本地工作区目录为 `./.pid_tuner_project_cli-workspace`
- 运行期 workspace 和测试临时目录默认被 Git 忽略
- 对敏感写操作建议先使用 `--dry-run`
- 做自动化集成时建议优先使用 `--json`
- `optimize run` 第一版当前只支持 `--source simulate`，设备优化会在后续补带安全边界的实现

## 文档

- [Usage Examples](./docs/usage_examples.md)
- [CLI Architecture](./docs/cli_target_architecture.md)
- [Product Analysis](./docs/phase0_product_cli_analysis.md)
- [Project Scope](./docs/project_analysis.md)
- [Roadmap](./docs/refactor_plan.md)

## 开发与测试

运行测试：

```bash
python -m unittest discover -s tests -v
```

## 反馈与贡献

欢迎提交 issue 指出 bug、文档问题、边界情况和使用体验上的问题。

如果你发现某个命令设计不清晰、输出不稳定或者存在安全隐患，也非常欢迎直接提出来。

同样欢迎通过 Pull Request 改进代码、测试和文档。

## License

本项目使用 [MIT License](./LICENSE)。
