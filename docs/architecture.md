# 工程架构

Battery IR Tester 是单机 Tkinter 应用，基于 **VusionGroup QAA SOP v2.3 第 6.2.4 节（Internal Resistance / Figure 8）**，通过 PyVISA 控制三台仪器完成锂电池直流内阻自动化测试。测试记录存于内存并实时计算 SOP 第 6 章统计指标，由用户导出 UTF-8 BOM CSV。

| 位置 | 职责 |
| :--- | :--- |
| [`main.py`](../src/battery_ir_tester/main.py) | 组装应用：初始化日志、创建 Tk 主窗口、`DeviceController` 和 `DataManager`。控制台命令 `battery-ir-tester`、`python -m battery_ir_tester` 和 `entry_point.py` 均调用 `main()`。 |
| [`measurement/`](../src/battery_ir_tester/measurement/) | **核心测试引擎**：`InternalResistanceTester`、`TestConfig`、`MeasurementRecord` 与多档位一致性汇总，不依赖 Tkinter，支持无硬件单元测试。 |
| [`gui/`](../src/battery_ir_tester/gui/) | 界面与线程调度：`MainWindow` 协调扫描、自动连接、内阻测试与紧急断载；`ConnectionPanel`、`ControlPanel`、`DataPanel` 分别负责设备连接、参数控制和结果/统计展示。 |
| [`connection/`](../src/battery_ir_tester/connection/) | VISA 资源扫描、幽灵/离线 USB 过滤、设备识别、去重与 LAN 固定 IP 优先选择。 |
| [`device/`](../src/battery_ir_tester/device/) | `BaseInstrument`（含单设备 `RLock` 并发保护）、`IT8811`、`DMM6500`、`Keysight34461A` 及 `DeviceController`（提供并行电压/电流读取与快速 `INP 0` 断载）。 |
| [`data/`](../src/battery_ir_tester/data/) | 内存记录管理、SOP 第 6 章统计（均值/中位数/标准差/$\mu\pm 2\sigma$/$\mu\pm 3\sigma$）与 CSV 导出。 |
| [`config.py`](../src/battery_ir_tester/config.py) | 仪器探测地址、超时、默认 CR 模式、SOP 7.2 电池预设与界面配置。 |

## 维护检查

- 修改测试流程或安全断载逻辑时，优先在 [`tests/test_internal_resistance.py`](../tests/test_internal_resistance.py) 补充无硬件单元测试，并保证 `INP 0` 在 `finally` 中必执行、通电时长 ≤ 2.0 s。
- [`Package Check`](../.github/workflows/package-check.yml) 在 Windows 上执行非 editable 安装，验证 `battery-ir-tester` 入口点并运行全部单元测试。
- [`scripts/probe_devices.py`](../scripts/probe_devices.py) 是实机 VISA 探测诊断脚本，需要连接仪器并在安装 Keysight IO Libraries / NI-VISA 的机器上运行。
