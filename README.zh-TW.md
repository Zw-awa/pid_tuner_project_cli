# pid_tuner_project_cli

[English](./README.md) | [简体中文](./README.zh-CN.md) | [繁體中文](./README.zh-TW.md)

[![Python](https://img.shields.io/badge/Python-3.10%2B-blue.svg)](https://www.python.org/)
[![License](https://img.shields.io/badge/License-MIT-green.svg)](./LICENSE)
[![Status](https://img.shields.io/badge/Status-Alpha-orange.svg)](#)
[![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20macOS%20%7C%20Linux-black.svg)](#支援的平台)

pid_tuner_project_cli 是一個以 workspace 為核心的 PID 調參命令列工具，涵蓋參數設定、trace 管理、效能分析、調參 proposal、session 編排、序列埠裝置互動、貝葉斯最佳化執行與結果匯出。

它適合希望把調參流程做得更清楚、更可重現、更便於自動化的工程師與開發者。

## 為什麼選擇這個專案？

- 以 workspace 為中心：profile、trace、proposal、session、report 都有統一落盤結構
- 預設更安全：關鍵寫入操作支援 `--dry-run`
- 方便自動化：高價值命令支援 `--json`
- 可漸進使用：預設先用 heuristic 後端，需要時再啟用 LLM
- 支援最佳化工作流：可執行 `bayes_only` / `bayes_llm`，並用即時 `matplotlib` 觀察搜尋過程
- 面向裝置實驗：內建序列埠探測、監聽、取樣與 PID 下發能力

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

如果你需要 LLM 與序列埠功能：

```bash
python -m pip install -e ".[llm,device]"
```

## 支援的平台

| 平台 | 狀態 | 說明 |
| --- | --- | --- |
| Windows | 支援 | 序列埠通常使用 `COM3` 這類埠名 |
| macOS | 支援 | 序列埠通常使用 `/dev/cu.usbserial-*` |
| Linux | 支援 | 序列埠通常使用 `/dev/ttyUSB0` 或 `/dev/ttyACM0` |

核心功能只要求 Python 3.10+。

序列埠功能依賴 `pyserial`。

LLM proposal 功能與 `bayes_llm` 最佳化模式依賴 `openai` 套件與相容的 API key。

## 什麼時候適合使用？

當你需要以下能力時，這個專案會很適合：

- 用結構化 workspace 管理 PID 調參過程，而不是零散腳本與檔案
- 先分析 trace，再決定是否調整 PID 參數
- 同時支援模擬、CSV 匯入與序列埠取樣三類輸入
- 支援帶即時視覺化的貝葉斯最佳化，並把產物歸檔到 output 目錄
- 在自動化腳本中取得穩定的 JSON 輸出
- 用 session 的方式反覆迭代，而不是手動記錄參數歷史

## pid_tuner_project_cli 的關鍵特性

- workspace 管理
- 預置 PID profile
- trace 匯入、模擬、瀏覽與分析
- 預設啟發式調參 proposal
- 可選 LLM proposal backend
- 貝葉斯最佳化模式：`bayes_only`、`bayes_llm`
- 最佳化過程即時 `matplotlib` 監看
- 每個 run 都會產出 `output/<run-id>` 工件包：JSON、HTML、PNG、CSV
- 多輪 tuning session
- 序列埠裝置命令：`probe`、`monitor`、`capture`、`send-pid`
- `--json` 機器可讀輸出
- `--dry-run` 安全預覽
- C 參數匯出

## 你可以用它做什麼？

- 初始化一個新的調參工作區
- 查看或建立 PID profile
- 先用模擬驗證調參流程
- 匯入實測 CSV 資料並分析控制效果
- 產生 proposal 並預覽序列埠指令
- 執行即時最佳化任務並回看完整工件包
- 啟動多輪 session 進行迭代調參
- 從序列埠裝置擷取 trace
- 將參數匯出為嵌入式 C 巨集或結構體

## 它是怎麼運作的？

1. 初始化 workspace。
2. 選擇一個 profile，其中包含初始 PID、參數邊界與目標指標。
3. 透過匯入 CSV、模擬或序列埠取樣產生 trace。
4. 對 trace 做指標分析。
5. 使用 heuristic 或 LLM backend 產生調參 proposal。
6. 當你需要多輪探索時，執行 `optimize` 進行即時貝葉斯搜尋。
7. 審查 proposal，視需要套用到 profile 或裝置。
8. 將 trace、proposal、session、optimization run、report 全部保存下來，便於追蹤與重現。

## 專案結構

```text
project-root/
├── docs/                    # 架構說明、範例與路線圖
├── examples/                # 預留給未來範例檔案與展示資源
├── src/
│   └── pid_tuner_project_cli/
│       ├── adapters/        # 序列埠與 LLM 等外部整合
│       ├── core/            # 領域模型、分析、協議、模擬、workspace
│       ├── services/        # trace、tune、session、report 等流程編排
│       ├── cli.py           # CLI 入口與命令分發
│       └── output.py        # 終端輸出與 JSON 輸出
├── tests/                   # subprocess 與領域測試
├── pyproject.toml
├── README.md
└── README.zh-TW.md
```

## 命令分組

| 命令組 | 作用 |
| --- | --- |
| `workspace` | 初始化、查看與診斷 workspace |
| `profile` | 列出、查看與建立 PID profile |
| `trace` | 匯入、模擬、列出與查看 trace |
| `analyze` | 分析已保存 trace 或原始 CSV |
| `tune` | 產生、查看與套用 proposal |
| `session` | 執行可重現的多步調參流程 |
| `optimize` | 執行帶即時監看的貝葉斯最佳化並輸出完整工件 |
| `device` | 探測序列埠、監聽訊息、取樣 trace、發送 PID |
| `report` | 彙總 trace/session 並匯出 C 程式碼 |

## Demo

從模擬開始的一條典型流程：

```bash
pid_tuner_project_cli workspace init
pid_tuner_project_cli trace simulate --profile speed --count 1
pid_tuner_project_cli trace list
pid_tuner_project_cli analyze trace <trace-id>
pid_tuner_project_cli tune propose <trace-id>
pid_tuner_project_cli tune apply <proposal-id> --dry-run
```

自動化友善的 JSON 流程：

```bash
pid_tuner_project_cli --json workspace status
pid_tuner_project_cli --json analyze trace <trace-id>
pid_tuner_project_cli --json tune propose <trace-id>
```

最佳化流程範例：

```bash
pid_tuner_project_cli workspace init
pid_tuner_project_cli optimize run --profile speed --mode bayes_only --strategy standard_bo --iterations 12
pid_tuner_project_cli optimize run --profile speed --mode bayes_llm --strategy digit_hierarchical --iterations 12
pid_tuner_project_cli optimize list
pid_tuner_project_cli optimize show <run-id>
```

## Installation & Usage

### 基礎安裝

```bash
python -m pip install -e .
```

### 可選依賴

```bash
python -m pip install -e ".[llm]"
python -m pip install -e ".[device]"
python -m pip install -e ".[llm,device]"
```

### 直接從原始碼執行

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

模擬並分析：

```bash
pid_tuner_project_cli trace simulate --profile speed --count 1
pid_tuner_project_cli analyze trace <trace-id>
```

產生 proposal：

```bash
pid_tuner_project_cli tune propose <trace-id>
pid_tuner_project_cli tune show <proposal-id>
```

執行 session：

```bash
pid_tuner_project_cli session start --profile speed --source simulate
pid_tuner_project_cli session iterate <session-id> --cycles 3 --apply
```

執行貝葉斯最佳化：

```bash
pid_tuner_project_cli optimize run --profile speed --mode bayes_only --iterations 12
pid_tuner_project_cli optimize run --profile speed --mode bayes_llm --strategy digit_hierarchical --iterations 12
pid_tuner_project_cli optimize list
```

連接裝置：

```bash
pid_tuner_project_cli device probe --port COM3
pid_tuner_project_cli device monitor --port COM3 --seconds 5
pid_tuner_project_cli device capture --port COM3 --profile speed --duration 10
pid_tuner_project_cli device send-pid --profile speed --dry-run
```

啟用 LLM backend：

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

## 最佳化輸出目錄

每次 `optimize run` 都會把產物寫到：

```text
.pid_tuner_project_cli-workspace/output/<run-id>/
```

典型內容包括：

- `dashboard.json`：圖表資料、trial 歷史、GP 切片資料
- `report.html`：獨立可開啟的報告頁
- `summary.json`：最佳 PID、最佳分數與執行摘要
- `trials.json`：完整試驗記錄表
- `live_snapshot.png`：最新即時圖快照
- `trace_001.csv`、`trace_002.csv` 等：每輪候選參數的響應資料

預設情況下，`optimize run` 會開啟一個即時 `matplotlib` 視窗。如果在無圖形介面的環境下執行，可以加 `--live-view none`。

## 補充說明

- 預設本地工作區目錄為 `./.pid_tuner_project_cli-workspace`
- 執行期 workspace 與測試暫存目錄預設被 Git 忽略
- 對敏感寫入操作建議先使用 `--dry-run`
- 做自動化整合時建議優先使用 `--json`
- `optimize run` 第一版目前只支援 `--source simulate`，裝置最佳化會在後續補上帶安全邊界的實作

## 文件

- [Usage Examples](./docs/usage_examples.md)
- [CLI Architecture](./docs/cli_target_architecture.md)
- [Product Analysis](./docs/phase0_product_cli_analysis.md)
- [Project Scope](./docs/project_analysis.md)
- [Roadmap](./docs/refactor_plan.md)

## 開發與測試

執行測試：

```bash
python -m unittest discover -s tests -v
```

## 回饋與貢獻

歡迎提交 issue 指出 bug、文件問題、邊界情況與使用體驗上的問題。

如果你發現某個命令設計不清楚、輸出不穩定，或存在安全隱患，也非常歡迎直接提出來。

同樣歡迎透過 Pull Request 改進程式碼、測試與文件。

## License

本專案使用 [MIT License](./LICENSE)。
