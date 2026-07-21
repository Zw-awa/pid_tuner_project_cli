# STM32 固件示例入口

CLI 仓库不重复保存 CMSIS、HAL、标准库和完整 Keil 工程，避免两份固件源码逐渐不一致。

经过 Keil 实际构建的完整示例统一维护在主项目：

- [STM32F103 标准库工程](https://github.com/Zw-awa/Automatically-adjust-PID-parameters/tree/main/examples/stm32f103_stdperiph_pid_tuner)
- [STM32G431 HAL 工程](https://github.com/Zw-awa/Automatically-adjust-PID-parameters/tree/main/examples/stm32g431_hal_pid_tuner)
- [STM32 示例总说明](https://github.com/Zw-awa/Automatically-adjust-PID-parameters/tree/main/examples)

下载或复制工程后，先使用串口助手确认 `INFO:READY` 和 `DATA`，再回到本仓库运行：

```powershell
pid-tuner config serial --port COM3 --baudrate 115200
pid-tuner device verify --profile speed
```

需要验证协议 v2 写入时，先关闭执行器或架空电机，再显式运行：

```powershell
pid-tuner device verify --profile speed --test-write
```

CLI 自身的协议样本位于 `tests/fixtures/`，用于自动测试解析、数据质量和 ACK/NACK 关联；
它们不是可编译的 STM32 工程。
