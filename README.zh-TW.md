# PID Tuner CLI

[English](README.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md)

一個用於 PID 模擬、CSV 分析、可重現調參實驗與 STM32 串口聯調的命令列工具。

## 快速開始

需要 Python 3.10 或更新版本：

```powershell
python -m pip install -e .
pid-tuner init
pid-tuner quickstart
```

`quickstart` 會建立工作區、產生模擬資料、檢查資料品質、計算指標並建立啟發式 PID
建議。它不會連線 STM32，也不會向裝置寫入參數。

如果找不到短命令，可以使用：

```powershell
python -m pid_tuner_project_cli quickstart
```

## 常用命令

| 目標 | 命令 |
| --- | --- |
| 檢查環境 | `pid-tuner doctor` |
| 分析 CSV | `pid-tuner analyze file data.csv` |
| 列出串口 | `pid-tuner ports` |
| 儲存預設串口 | `pid-tuner config serial --port COM3` |
| 檢查 STM32 通訊 | `pid-tuner device verify --profile speed` |
| 監看 MCU 訊息 | `pid-tuner device monitor --seconds 5` |
| 擷取 100 筆資料 | `pid-tuner device capture --profile speed --count 100` |
| 預覽 PID 下發 | `pid-tuner device send-pid --profile speed --dry-run` |

串口與 LLM 是可選依賴：

```powershell
python -m pip install -e ".[device]"
python -m pip install -e ".[llm]"
```

## 安全原則

- 資料品質不合格時不產生或套用建議。
- 第一次寫入裝置前必須使用 `--dry-run`。
- 裝置更新預設要求 request ID、loop 與實際生效參數全部相符。
- 目前貝葉斯最佳化只允許軟體模擬來源。
- 過流、超速、急停、看門狗與回滾必須由韌體獨立實作。

## 文件

- [簡體中文快速開始](docs/quickstart.zh-CN.md)
- [STM32 與串口聯調](docs/device-guide.zh-CN.md)
- [命令參考](docs/command-reference.zh-CN.md)
- [架構與安全邊界](docs/architecture.md)
- [STM32 完整工程入口](examples/README.md)

## 測試

```powershell
$env:PYTHONPATH = "src"
python -m unittest discover -s tests -v
```

專案自有程式碼使用 [MIT License](LICENSE)。
