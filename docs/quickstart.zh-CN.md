# 中文快速开始

本指南只要求会打开 PowerShell 和复制命令，不要求会使用 Git。

## 1. 检查 Python

```powershell
python --version
```

需要 Python 3.10 或更高版本。如果系统提示找不到 `python`，重新安装 Python，并勾选
“Add Python to PATH”。

## 2. 安装 CLI

在包含 `pyproject.toml` 的项目目录运行：

```powershell
python -m pip install -e .
```

验证入口：

```powershell
pid-tuner --version
pid-tuner --help
```

如果短命令不可用，后续把 `pid-tuner` 换成：

```powershell
python -m pid_tuner_project_cli
```

## 3. 初始化并体验

```powershell
pid-tuner init
pid-tuner quickstart
```

运行成功后会显示 trace ID 和 proposal ID。ID 每次都不同，请复制终端实际输出，不要照抄
文档中的占位符。

```powershell
pid-tuner trace list
pid-tuner tune show <实际的-proposal-id>
pid-tuner tune apply <实际的-proposal-id> --dry-run
```

`--dry-run` 只显示结果，不修改 profile。

## 4. 分析自己的 CSV

```powershell
pid-tuner analyze file D:\data\speed.csv
```

CSV 至少需要 `timestamp,target,actual`，推荐同时提供 `error,output`。时间戳必须递增，数值
必须有限，并且 `error` 应等于 `target - actual`。

如果希望把 CSV 保存到工作区：

```powershell
pid-tuner trace import --profile speed D:\data\speed.csv
pid-tuner trace list
```

## 5. 准备连接 STM32

```powershell
python -m pip install -e ".[device]"
pid-tuner ports
pid-tuner config serial --port COM3 --baudrate 115200
pid-tuner doctor
```

然后继续阅读 [设备联调指南](device-guide.zh-CN.md)。

## 常见错误

| 现象 | 处理方法 |
| --- | --- |
| 找不到 `pid-tuner` | 关闭并重新打开 PowerShell，或使用 `python -m pid_tuner_project_cli` |
| 工作区未初始化 | 运行 `pid-tuner init` |
| 找不到 profile | 运行 `pid-tuner profile list`，复制真实 ID |
| CSV 被拒绝 | 检查样本数、时间戳、NaN/Inf 和 error 列 |
| 串口命令提示缺少 pyserial | 运行 `python -m pip install -e ".[device]"` |
