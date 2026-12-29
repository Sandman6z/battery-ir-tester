# Battery IR Tester — 锂电池内阻自动化测试工具 (SOP 6.2.4)

基于 **VusionGroup QAA SOP 第 6.2.4 节（Internal Resistance / Figure 8）** 实现的锂电池直流内阻自动化测试工具，演进自 [smartInstrument](https://github.com/Sandman6z/smartInstrument)。

## 硬件拓扑（SOP Figure 8）

| 仪器 | 角色 | 连接方式 | 接线说明 |
| :--- | :--- | :--- | :--- |
| **Keithley DMM6500** | 电压表（DCV） | LAN (`192.168.1.89`) / USB | 直接并联在电池正负极两端（四线开尔文接法） |
| **Keysight 34461A** | 电流表（DCI） | LAN (`192.168.1.88`) / USB | 串联在电子负载回路中（插 3A 电流孔） |
| **ITECH IT8811** | 电子负载（CR / CC） | USB | 与 34461A 串联接入电池两端 |

## 测试流程与逻辑（SOP 6.2.4）

1. 确保电子负载断开（`INP 0`），设置负载模式（默认 **CR 恒阻 Ω**，支持切换 **CC 恒流 mA**）与设定值；
2. 由 `DMM6500` 测量空载开路电压 $V_{idle}$；
3. 快速接通电子负载（`INP 1`），精确延迟 **1.0 s**（可配置）；
4. 并行读取 `DMM6500` 的负载电压 $V_{load}$ 与 `34461A` 的负载电流 $I_{load}$；
5. 在 `finally` 中**立即断开负载**（`INP 0`），确保总通电时间严格控制在不晚于 **2.0 s**（超时自动标 `WARN`，异常或急停亦立即断载）；
6. 按公式计算直流内阻：
   $$R_i = \frac{V_{idle} - V_{load}}{I_{load}}$$
7. 支持多档位负载连续测试、SOP 第 7.2 节常见电池预设、SOP 第 6 章实时统计汇总（$N$、$\mu$、中位数、$\sigma$、Min/Max、$\mu \pm 2\sigma$、$\mu \pm 3\sigma$）及 UTF-8 BOM CSV 导出。

## 快速运行

```powershell
# 运行图形界面
uv run --no-dev python entry_point.py

# 运行单元测试
uv run --no-dev python -m unittest discover -s tests -v
```
