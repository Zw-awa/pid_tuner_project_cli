# PID Tuner CLI

[English](README.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md)

一个面向 PID 仿真、CSV 分析和 STM32 串口联调的命令行工具。

它把 profile、采样数据、分析结果、参数建议和实验记录保存到同一个工作区，适合已经会使用
Keil/CubeMX，但刚接触 Python 和命令行的嵌入式学习者。

## 第一次使用

需要 Python 3.10 或更高版本。在项目目录打开 PowerShell：

```powershell
python -m pip install -e .
pid-tuner init
pid-tuner quickstart
```

`quickstart` 会自动完成：

1. 创建工作区（尚未创建时）。
2. 使用预置 `speed` profile 生成一段软件仿真数据。
3. 检查数据质量并计算控制指标。
4. 生成一个不依赖 API key 的启发式 PID 建议。
5. 告诉你下一条可以执行的命令。

它不会连接 STM32，也不会向设备下发参数。

如果安装后找不到 `pid-tuner`，可使用完全等价的长命令：

```powershell
python -m pid_tuner_project_cli quickstart
```

## 按目标选择命令

| 目标 | 命令 |
| --- | --- |
| 检查环境缺什么 | `pid-tuner doctor` |
| 体验完整本地流程 | `pid-tuner quickstart` |
| 查看预置控制环 | `pid-tuner profile list` |
| 分析一个 CSV | `pid-tuner analyze file data.csv` |
| 生成软件仿真 trace | `pid-tuner trace simulate --profile speed` |
| 查看电脑上的串口 | `pid-tuner ports` |
| 保存默认串口 | `pid-tuner config serial --port COM3` |
| 一键检查 STM32 通信 | `pid-tuner device verify --profile speed` |
| 监听 STM32 数据 | `pid-tuner device monitor --seconds 5` |
| 采集 100 个样本 | `pid-tuner device capture --profile speed --count 100` |
| 预览要发送的 PID | `pid-tuner device send-pid --profile speed --dry-run` |
| 运行贝叶斯优化 | `pid-tuner optimize run --profile speed --iterations 8 --live-view none` |

完整参数见 [命令参考](docs/command-reference.zh-CN.md)。

## 连接 STM32

安装串口依赖：

```powershell
python -m pip install -e ".[device]"
pid-tuner ports
pid-tuner config serial --port COM3 --baudrate 115200
pid-tuner doctor
pid-tuner device verify --profile speed
```

`COM3` 必须替换为 `pid-tuner ports` 实际显示的端口。

固件应输出协议 v2 消息：

```text
DATA:speed:0.100000,100.0,95.0,5.0,88.0
```

参数更新使用 request ID 严格确认：

```text
PID:<request_id>:<loop>:<kp>,<ki>,<kd>
ACK:<request_id>:<loop>:<applied_kp>,<applied_ki>,<applied_kd>
NACK:<request_id>:<loop>:<reason>
```

CLI 只有在 request ID、控制环和实际生效参数全部匹配时才认为更新成功。
详细接线、初始化清单和分阶段联调方法见 [设备联调指南](docs/device-guide.zh-CN.md)。

`device verify` 默认只读：它检查 READY、DATA、时间戳、采样间隔和 error 字段，但不会发送
PID。只有显式增加 `--test-write` 并收到严格匹配 ACK 后，才会报告协议 v2 写入已确认。

## 工作区是什么

默认工作区位于当前目录：

```text
.pid_tuner_project_cli-workspace/
├── workspace.json       全局配置
├── profiles/            PID、参数边界、目标指标和输出限幅
├── traces/              仿真、CSV 或设备采集数据
├── proposals/           参数建议及应用状态
├── sessions/            多轮调参记录
├── optimization_runs/   优化任务元数据
├── output/              HTML、JSON、PNG 和每轮 CSV
└── reports/             报告和 C 参数导出
```

指定其他位置时，全局参数必须写在子命令之前：

```powershell
pid-tuner --workspace D:\pid-workspace init
pid-tuner --workspace D:\pid-workspace quickstart
```

## CSV 格式

推荐表头：

```csv
timestamp,target,actual,error,output
0.000000,100.0,0.0,100.0,100.0
0.010000,100.0,8.0,92.0,100.0
```

工具会拒绝样本过少、时间戳不递增、NaN/Inf、`error != target - actual` 等不可靠数据。

## 安全边界

- `quickstart`、仿真和 CSV 分析不会访问设备。
- `device send-pid` 默认等待协议 v2 ACK；超时不能视为成功。
- 第一次向设备发送参数前必须先使用 `--dry-run`。
- `--no-await-ack` 只用于协议 bring-up，不能证明参数已经生效。
- profile 的 `output_limits` 应与固件 PWM/控制输出单位一致。
- CLI 不能替代过流、超速、急停、看门狗、传感器故障处理和参数回滚。

## 可选功能

LLM 建议：

```powershell
python -m pip install -e ".[llm]"
$env:DEEPSEEK_API_KEY = "your-key"
pid-tuner tune propose <trace-id> --backend llm
```

设备与 LLM 一起安装：

```powershell
python -m pip install -e ".[device,llm]"
```

自动化脚本可以使用 `--json`：

```powershell
pid-tuner --json doctor
pid-tuner --json analyze file data.csv
```

## 文档

- [中文快速开始](docs/quickstart.zh-CN.md)
- [STM32/串口设备联调](docs/device-guide.zh-CN.md)
- [命令参考](docs/command-reference.zh-CN.md)
- [架构与数据流](docs/architecture.md)
- [STM32 完整工程入口](examples/README.md)

## 开发验证

```powershell
$env:PYTHONPATH = "src"
python -m unittest discover -s tests -v
```

项目自有代码使用 [MIT License](LICENSE)。
