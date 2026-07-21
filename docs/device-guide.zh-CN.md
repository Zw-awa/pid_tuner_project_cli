# STM32 与串口设备联调指南

本指南假设 STM32 固件已经初始化时钟、UART、中断/回调、1 ms 时间基准和 PID 主循环。
CLI 不会替你完成 MCU 初始化。

## 1. 先检查固件输出

暂时禁止电机/PWM 输出，只保留软件对象或空载采样。使用普通串口助手确认能看到：

```text
INFO:READY:speed:...
DATA:speed:0.100000,100.0,95.0,5.0,88.0
```

没有 DATA 时，优先检查：

- UART 是否在 PID 模块之前初始化。
- 主循环是否持续调用协议轮询函数。
- TX/RX 是否交叉、GND 是否共地。
- 波特率、时钟和 `8N1` 是否一致。
- USART 中断或 HAL 回调是否转发给协议模块。

## 2. 让 CLI 找到串口

```powershell
python -m pip install -e ".[device]"
pid-tuner ports
```

保存默认端口后，后续命令不必重复写 `--port`：

```powershell
pid-tuner config serial --port COM3 --baudrate 115200 --timeout 1
pid-tuner doctor
```

## 3. 分阶段验证

只验证端口能否打开：

```powershell
pid-tuner device probe
```

一键执行默认只读验证：

```powershell
pid-tuner device verify --profile speed
```

它会检查匹配的 READY、至少 20 个 DATA、时间戳递增、采样间隔、有限数值以及
`error = target - actual`。如果打开串口时设备早已启动，没看到 READY 只会给出提示，
有效 DATA 仍可通过检查。

只监听并查看原始解析消息：

```powershell
pid-tuner device monitor --seconds 5 --max-messages 20
```

采集固定数量，避免不知道何时结束：

```powershell
pid-tuner device capture --profile speed --count 100
```

也可以按时间结束：

```powershell
pid-tuner device capture --profile speed --duration 10
```

`--count` 和 `--duration` 至少提供一个，否则 CLI 会拒绝运行，防止无限等待。

## 4. 预览和发送 PID

先预览：

```powershell
pid-tuner device send-pid --profile speed --dry-run
```

确认 profile、控制环名称、单位和参数边界正确后，才去掉 `--dry-run`：

```powershell
pid-tuner device send-pid --profile speed
```

默认行为是等待严格匹配的 ACK。下列情况都会判定失败：

- 收到 NACK。
- request ID 不同。
- loop 名称不同。
- ACK 中实际生效的 Kp/Ki/Kd 与请求值不同。
- 超时没有收到匹配 ACK。

超时后不能假设参数已经生效。

也可以用验证命令发送“当前相同 PID”并检查严格 ACK：

```powershell
pid-tuner device verify --profile speed --test-write
```

这仍可能让固件重新应用参数或重置控制器内部状态，必须先关闭执行器、架空电机或确保机械安全。

## 5. 接入真实小车

建议顺序：

1. 软件对象 + 串口助手。
2. 软件对象 + CLI monitor/capture。
3. 读取真实传感器，但执行器输出保持关闭。
4. 低功率、架空轮胎或安全支架测试固定 PID。
5. 采集 CSV 并离线分析。
6. 只预览 proposal 和串口命令。
7. 人工确认后单次下发。
8. 最后才考虑 session 或自动优化。

固件侧必须独立实现输出限幅、过流、超速、急停、看门狗、异常传感器处理和安全回滚。
