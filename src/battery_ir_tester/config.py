class Config:
    """应用配置类"""

    # IT8811默认配置
    IT8811_DEFAULT_RESISTANCE = "1000"  # 默认电阻值（Ω）
    IT8811_DEFAULT_OUTPUT = "OFF"  # 默认输出状态

    # DMM6500默认配置
    DMM6500_DEFAULT_MODE = "VOLT:DC"  # 默认测量模式

    # 应用标识（用于本地缓存目录 %LOCALAPPDATA%\<APP_ID>）
    APP_ID = "battery-ir-tester"

    # 设备标识
    IT8811_USB_ID = "0x2EC7::0x8800"

    # 局域网仪器自动发现（不依赖固定 IP）
    LAN_SUBNETS = []            # 留空 = 自动扫描本机所在的每个 /24 网段；也可指定如 ["192.168.1.0/24"]
    LAN_EXTRA_HOSTS = []        # 不在本机网段内的仪器 IP，可在此补充
    LAN_PORT_TIMEOUT_S = 0.5    # 端口探测超时（秒）
    LAN_SCAN_CONCURRENCY = 512  # 端口探测并发数
    SCAN_IDN_TIMEOUT_MS = 1500  # 扫描阶段 *IDN? 超时（毫秒）

    # 连接配置
    CONNECTION_TIMEOUT = 3000  # 连接超时时间（毫秒）

    # 电阻调节步长（保留兼容）
    RESISTANCE_STEP = 100  # Ω

    # 锂电池内阻测试默认参数（SOP 6.2.4）
    BATTERY_DEFAULT_LOAD_MODE = "CR"          # 默认恒阻模式（CR: Ω, CC: mA）
    BATTERY_DEFAULT_LOAD_VALUES = "100"       # 默认负载电阻（Ω，约 30mA@3V），支持逗号分隔多档位
    BATTERY_LOAD_DELAY_S = 1.0                # SOP 6.2.4: 加载后延迟 1s 测量
    BATTERY_MAX_LOAD_DURATION_S = 2.0         # SOP 6.2.4: 通电后最晚 2s 必须断开负载
    BATTERY_REST_BETWEEN_LOADS_S = 2.0        # 多档位负载之间的恢复间隔（s）
    BATTERY_SAMPLE_PREFIX = "DUT"             # 默认样品编号前缀

    # SOP Section 7.2 常见电池预设 (名称 -> 参数字典，默认 CR 等效阻值)
    BATTERY_PRESETS = {
        "自定义": None,
        "CR2450 标准/低温 (~30mA / 100Ω)": {
            "mode": "CR", "loads": "100", "ocv_min": 3.2, "ocv_max": 3.5, "vload_min": 2.8
        },
        "Pouch 卷绕 <1200mAh (~30mA / 100Ω)": {
            "mode": "CR", "loads": "100", "ocv_min": 3.1, "ocv_max": 3.5, "vload_min": 2.9
        },
        "Pouch 叠片 <1200mAh (~30mA / 100Ω)": {
            "mode": "CR", "loads": "100", "ocv_min": 3.1, "ocv_max": 3.5, "vload_min": 2.8
        },
        "Pouch 卷绕 1200-2000mAh (~60mA / 50Ω)": {
            "mode": "CR", "loads": "50", "ocv_min": 3.1, "ocv_max": 3.5, "vload_min": 2.9
        },
        "Pouch 叠片 1200-2000mAh (~60mA / 50Ω)": {
            "mode": "CR", "loads": "50", "ocv_min": 3.1, "ocv_max": 3.5, "vload_min": 2.8
        },
        "Pouch 卷绕 2000-3000mAh (~100mA / 30Ω)": {
            "mode": "CR", "loads": "30", "ocv_min": 3.1, "ocv_max": 3.5, "vload_min": 2.9
        },
        "Pouch 叠片 2000-3000mAh (~100mA / 30Ω)": {
            "mode": "CR", "loads": "30", "ocv_min": 3.1, "ocv_max": 3.5, "vload_min": 2.8
        },
        "Pouch 卷绕 ≥3000mAh (~150mA / 20Ω)": {
            "mode": "CR", "loads": "20", "ocv_min": 3.1, "ocv_max": 3.5, "vload_min": 2.9
        },
        "Pouch 叠片 ≥3000mAh (~150mA / 20Ω)": {
            "mode": "CR", "loads": "20", "ocv_min": 3.1, "ocv_max": 3.5, "vload_min": 2.8
        },
        "CP583083 Hermes (~500mA / 6Ω)": {
            "mode": "CR", "loads": "6", "ocv_min": 3.0, "ocv_max": 3.5, "vload_min": 2.9
        },
    }

    # GUI配置
    WINDOW_TITLE = "锂电池内阻自动化测试工具 (SOP 6.2.4)"
    WINDOW_GEOMETRY = "1120x740"

    # 日志配置
    LOG_ENABLED = True
    LOG_LEVEL = "INFO"
