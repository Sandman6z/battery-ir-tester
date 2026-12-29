"""特定电池型号的专项内阻测试规则定义。

当前已录入:
- CP583083: 稳态内阻 (800 mA / 10 s) + 脉冲内阻 (1 A / 200 ms × ≥5) + 去钝化 (100–200 mA)

后续如需为其他电池型号增加专项规则，只需在 BATTERY_MODEL_PROFILES 中新增一项即可。
"""
from dataclasses import dataclass, field
from typing import Dict, List, Optional


@dataclass(frozen=True)
class SteadyStateSpec:
    """稳态内阻测试规范"""
    current_ma: float = 800.0          # 恒流放电电流 (mA)
    duration_s: float = 10.0           # 放电总时长 (s)
    sample_window_s: float = 1.0       # 在结束前的采样窗口 (s)
    sample_interval_s: float = 0.25    # 窗口内采样间隔 (s)
    max_duration_s: float = 12.0       # 安全超时阈值 (s)


@dataclass(frozen=True)
class PulseSpec:
    """脉冲内阻测试规范"""
    current_ma: float = 1000.0         # 恒流放电电流 (mA)
    pulse_duration_s: float = 0.2      # 单次脉冲时长 (s, 200 ms)
    min_pulses: int = 5                # 最少脉冲次数
    rest_intervals_s: Dict[str, float] = field(
        default_factory=lambda: {
            "常温": 120.0,             # 常温下间隔 2 分钟
            "0℃": 300.0,               # 0℃ 下间隔 5 分钟
        }
    )
    require_oscilloscope: bool = True  # 是否要求示波器采集完整波形
    ocv_recovery_tolerance_mv: float = 50.0  # OCV 基本回位参考阈值 (mV)


@dataclass(frozen=True)
class DepassivationSpec:
    """去钝化预处理规范"""
    min_current_ma: float = 100.0      # 放电电流下限 (mA)
    max_current_ma: float = 200.0      # 放电电流上限 (mA)
    default_current_ma: float = 150.0  # 默认放电电流 (mA)
    sample_interval_s: float = 1.0     # 电压监测间隔 (s)
    max_duration_s: float = 3600.0     # 单次去钝化最大安全时长 (s, 1 小时)
    rest_after_min: str = "30~60 分钟" # 完成后静置时间提示


@dataclass(frozen=True)
class BatteryModelProfile:
    """单个电池型号的完整专项测试规则"""
    model_id: str
    display_name: str
    description: str
    temperatures: List[str] = field(default_factory=lambda: ["常温", "0℃"])
    steady_state: Optional[SteadyStateSpec] = None
    pulse: Optional[PulseSpec] = None
    depassivation: Optional[DepassivationSpec] = None
    cell_isolation_note: str = ""
    extra_notes: str = ""

    def get_rest_interval_s(self, temperature: str) -> float:
        if self.pulse is None:
            return 0.0
        return self.pulse.rest_intervals_s.get(temperature, 120.0)


# ── 型号规则注册表（后续新增型号直接在此追加） ──

BATTERY_MODEL_PROFILES: Dict[str, BatteryModelProfile] = {
    "CP583083": BatteryModelProfile(
        model_id="CP583083",
        display_name="CP583083 专项测试规则",
        description="稳态内阻 + 脉冲内阻（常温 / 0℃，共 4 项）+ 去钝化预处理",
        temperatures=["常温", "0℃"],
        steady_state=SteadyStateSpec(
            current_ma=800.0,
            duration_s=10.0,
            sample_window_s=1.0,
            sample_interval_s=0.25,
            max_duration_s=12.0,
        ),
        pulse=PulseSpec(
            current_ma=1000.0,
            pulse_duration_s=0.2,
            min_pulses=5,
            rest_intervals_s={
                "常温": 120.0,
                "0℃": 300.0,
            },
            require_oscilloscope=True,
            ocv_recovery_tolerance_mv=50.0,
        ),
        depassivation=DepassivationSpec(
            min_current_ma=100.0,
            max_current_ma=200.0,
            default_current_ma=150.0,
            sample_interval_s=1.0,
            max_duration_s=3600.0,
            rest_after_min="30~60 分钟",
        ),
        cell_isolation_note=(
            "稳态测试与脉冲测试应使用不同电池；若必须使用同一块电池，需间隔至少 1 小时并做好记录。"
        ),
        extra_notes=(
            "存放一段时间未用的电池会有钝化效应（试产机拆下的一般没有），应先去钝化至电压下降并回升稳定，"
            "静置 0.5~1 小时后再测试。多节电池可串联去钝化以节省时间。"
            "脉冲 200 ms 阶段建议使用示波器测量电压并保存含前后段的完整波形。"
        ),
    ),
}


def get_model_profile(model_id: str) -> Optional[BatteryModelProfile]:
    """根据型号 ID 获取测试规则"""
    return BATTERY_MODEL_PROFILES.get(model_id)


def list_model_ids() -> List[str]:
    """列出所有已配置专项规则的电池型号"""
    return list(BATTERY_MODEL_PROFILES.keys())
