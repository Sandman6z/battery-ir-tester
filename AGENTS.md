# AGENTS.md — AI 协作与运维排障手册

本文件面向协助使用或维护 **Battery IR Tester（锂电池内阻自动化测试工具，SOP 6.2.4）** 的 AI 编程助手与测试工程师。

## 1. 项目定位与范围边界

- 本仓库**仅实现** VusionGroup QAA SOP v2.3 第 6.2.4 节（Internal Resistance / Figure 8）锂电池直流内阻测试与第 6 章统计汇总。
- **不要**在此仓库混入其他测试工位/SOP 章节功能；通用自动化测试工具请前往上游 `Sandman6z/smartInstrument`。
- 默认负载模式必须保持为 **CR（恒阻 Ω）**，支持界面切换为 **CC（恒流 mA）**。

## 2. 运行前置条件（Windows）

1. **VISA 驱动（必须先安装）**：
   - 安装 [Keysight IO Libraries Suite](https://www.keysight.com/) 或 NI-VISA（提供 `visa32.dll`）。
   - 安装后后台 Keysight VISA 服务会自动运行，**无需**保持 Connection Expert 图形界面打开。
2. **uv 工具**：
   - 如未安装，在 PowerShell 执行：`powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`。
3. **禁止使用 Docker 运行本工具**：
   - 本工具是 Windows Tkinter 桌面 GUI，且直接依赖本地 USB-TMC 驱动和 `visa32.dll`，不适合容器化。

## 3. 常用命令

> **重要**：始终带 `--no-dev`！开发依赖组包含 `nuitka`，不加 `--no-dev` 会触发漫长的编译/安装过程。

```powershell
# 启动图形界面（或直接双击根目录的 启动内阻测试.bat）
uv run --no-dev python entry_point.py

# 运行无硬件单元测试
uv run --no-dev python -m unittest discover -s tests -v

# 实机 VISA 资源扫描诊断（需要连接仪器）
uv run --no-dev python scripts/probe_devices.py

# 打包为单文件 Windows EXE（可选）
uv sync --locked --group dev
uv run --locked python scripts/build_nuitka.py
```

## 4. 硬件拓扑与接线规范（SOP Figure 8）

| 仪器 | 角色 | 默认通信地址 | 接线要求 |
| :--- | :--- | :--- | :--- |
| **Keithley DMM6500** | 电压表（DCV） | LAN `192.168.1.89` / USB | **四线开尔文接法**：表笔必须直接夹在电池正负极极耳上，不可接在电子负载端子上（否则会混入导线压降导致 $V_{load}$ 偏低、$R_i$ 偏大） |
| **Keysight 34461A** | 电流表（DCI） | LAN `192.168.1.88` / USB | 串联在电子负载回路中，**插 3A 电流孔** |
| **ITECH IT8811** | 电子负载（CR/CC） | USB | 与 34461A 串联接入电池两端，初始化默认 `INP 0` + `FUNC RES`（CR） |

## 5. 常见故障排障清单（AI 协助排障优先按此顺序检查）

### 5.1 局域网仪器 `192.168.1.88` / `192.168.1.89` 连不上或搜不到
1. **检查 USB 网卡是否退回 `169.254.x.x`**：
   - 执行 `Get-NetIPAddress -AddressFamily IPv4` 查看连接仪器交换机的有线网卡（如 `以太网 2` / `以太网 4`，热插拔后编号可能变化）。
   - 如果变成 `169.254.x.x`，需要管理员 PowerShell 配置静态 IP（AI 无法绕过 UAC，请提示用户在管理员终端执行）：
     ```powershell
     New-NetIPAddress -InterfaceAlias "<你的以太网名称>" -IPAddress 192.168.1.100 -PrefixLength 24
     ```
2. **检查 VPN / 组网虚拟网卡路由冲突**：
   - 执行 `Get-NetRoute -DestinationPrefix 192.168.1.0/24` 检查是否有 VPN（如 EasyTier `et_*`）占用了 `192.168.1.0/24` 网段。
   - 正常情况下，物理有线网卡配置 `192.168.1.100/24` 后其路由 Metric 更低会自动优先；若目标 IP 在物理网口无 ARP 回复，Windows 会错误回退到 VPN 网卡导致超时。
3. **检查仪器前面板 IP 与网线指示灯**：
   - `Test-Connection 192.168.1.88 -Count 2`、`Test-Connection 192.168.1.89 -Count 2`、`arp -a`。
   - DMM6500 在前面板 `MENU -> System -> Communication -> LAN` 确认 IP 是否为 `192.168.1.89` 且网口灯常亮/闪烁。

### 5.2 IT8811 报 `VI_ERROR_RSRC_NFOUND (-1073807343)`
- 通常是 Keysight Connection Expert 缓存了历史拔掉的 USB 幽灵设备。
- 代码中的 `ConnectionManager` 已自动跳过 `open_resource` 失败的幽灵设备；如果仍异常，重新插拔 IT8811 USB 线后点击界面“重新扫描设备”。

### 5.3 测出 `FAIL` 但仪器工作正常
- 常见原因是触发了 SOP 电池预设中的可选限值（如 `V_load < 2.9V`），请先确认：
  1. DMM6500 电压表笔是否直接夹在电池两端（而非负载接线柱）；
  2. 当前测试电池型号是否与所选 SOP 预设匹配，或清空界面上的可选限值框再测。

## 6. 代码修改红线（Safety Invariants）

1. **防过放安全底线**：任何测量路径（正常完成、异常抛错、用户急停、关闭窗口、重新扫描）必须在 `finally` 或断开前调用 `set_load_input(False, fast=True)` 立即发送 `INP 0`。
2. **通电时长 ≤ 2.0 s**：保持 `set_input_fast` 不做阻塞式 `INP?` 轮询，电压与电流并行读取，超出 `max_load_duration_s` 自动标 `WARN`。
3. **单设备 I/O 线程安全**：`BaseInstrument` 使用 `self._io_lock`（`RLock`）保护 VISA 会话，避免“强制断开负载”与测试线程并发读写冲突。
4. **改完必须验证**：提交前运行 `uv run --no-dev python -m unittest discover -s tests -v`。
