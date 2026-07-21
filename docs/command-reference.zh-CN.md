# 命令参考

短入口为 `pid-tuner`，兼容入口为 `pid_tuner_project_cli` 和
`python -m pid_tuner_project_cli`。

全局选项必须放在命令组前：

```powershell
pid-tuner --workspace D:\pid-workspace --json status
```

## 新手入口

| 命令 | 说明 |
| --- | --- |
| `init [--force]` | 初始化工作区；`--force` 会重建配置和预置 profile |
| `status` | 查看工作区对象数量 |
| `doctor` | 检查 Python、写权限、pyserial、串口、LLM 包和 API key |
| `quickstart` | 自动完成仿真、分析和启发式 proposal |
| `ports` | 枚举当前串口 |

## config

```powershell
pid-tuner config show
pid-tuner config serial --port COM3 --baudrate 115200 --timeout 1 --encoding utf-8
```

未提供的串口字段会保留当前值。

## profile

```powershell
pid-tuner profile list
pid-tuner profile show speed
pid-tuner profile create my-loop --name "我的控制环" --kp 1 --ki 0.1 --kd 0.05 `
  --kp-min 0 --kp-max 10 --ki-min 0 --ki-max 5 --kd-min 0 --kd-max 2 `
  --max-overshoot-pct 5 --max-settling-time-s 1 --max-sse-pct 1 `
  --output-min -100 --output-max 100
```

## trace 与 analyze

```powershell
pid-tuner trace simulate --profile speed --count 1
pid-tuner trace import --profile speed data.csv
pid-tuner trace list
pid-tuner trace show <trace-id>
pid-tuner analyze trace <trace-id>
pid-tuner analyze file data.csv
```

## tune

```powershell
pid-tuner tune propose <trace-id> --backend heuristic
pid-tuner tune show <proposal-id>
pid-tuner tune apply <proposal-id> --dry-run
pid-tuner tune apply <proposal-id>
```

`tune apply` 修改的是工作区 profile，不会自动写入 MCU。

## device

```powershell
pid-tuner device ports
pid-tuner device probe [--port COM3]
pid-tuner device monitor [--port COM3] --seconds 5 --max-messages 20
pid-tuner device verify [--port COM3] --profile speed --seconds 5 --count 20
pid-tuner device capture [--port COM3] --profile speed --count 100
pid-tuner device send-pid [--port COM3] --profile speed --dry-run
```

手工指定参数：

```powershell
pid-tuner device send-pid --loop speed --kp 1 --ki 0.1 --kd 0.05 --dry-run
```

`device verify` 默认只读。增加 `--test-write` 后，它会发送 profile 当前相同 PID，并且只有
收到 request ID、loop 和参数全部匹配的 ACK 才确认协议 v2 写入成功。

## session

```powershell
pid-tuner session start --profile speed --source simulate
pid-tuner session iterate <session-id> --cycles 3 --apply
pid-tuner session status <session-id>
pid-tuner session list
```

设备 session 必须指定 `--count` 或 `--capture-duration`；使用 `--apply` 时还必须显式提供
`--push-device`。

## optimize

```powershell
pid-tuner optimize run --profile speed --mode bayes_only --iterations 12
pid-tuner optimize list
pid-tuner optimize show <run-id>
```

当前设备来源优化尚未开放，`optimize run` 只支持安全的软件仿真来源。

## report

```powershell
pid-tuner report trace <trace-id>
pid-tuner report session <session-id>
pid-tuner report export-c --profile speed --format define --output speed_pid.h
```
