# CLI 架构与数据流

## 分层

```text
cli.py
  ├─ services/      用例编排、工作区写入和安全检查
  ├─ core/          模型、分析、仿真、协议和优化算法
  └─ adapters/      串口与 LLM 等外部系统
```

`core` 不负责命令行解析或串口打开；`adapters` 不决定调参策略；`services` 负责把一次用户操作
组织成可追踪的工作流。

## 数据流

```text
仿真 / CSV / STM32 DATA
          ↓
        trace
          ↓ 数据质量门控
   PerformanceMetrics
          ↓
 heuristic / LLM / BO
          ↓
       proposal
          ↓ 人工确认
 profile 更新 / 协议 v2 下发
```

## 安全设计

- 数据质量不合格时不生成或应用建议。
- profile 同时保存 PID 边界、目标指标和可选输出限幅。
- 单次参数变化受到 `max_change_ratio` 限制。
- 设备更新默认要求 request ID、loop 和实际生效参数全部匹配。
- device session 不会因为 `--apply` 就隐式写设备，还必须提供 `--push-device`。
- 当前 BO 只允许软件仿真来源，实机闭环优化仍处于禁用状态。

## 工作区兼容性

工作区 JSON 是用户数据，不应把它当成缓存随意删除。后续修改模型时应优先提供向后兼容默认值，
并在需要破坏性迁移时提高 `WorkspaceConfig.version`。
