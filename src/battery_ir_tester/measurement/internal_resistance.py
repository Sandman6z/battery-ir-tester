from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable, List, Optional, Tuple
import logging
import math
import time


@dataclass
class TestConfig:
    """SOP 6.2.4 锂电池内阻测试参数配置"""
    load_mode: str = "CR"                     # "CR" (Ω, 默认) 或 "CC" (mA)
    load_values: List[float] = field(default_factory=lambda: [100.0])
    load_delay_s: float = 1.0                 # 加载后延迟测量时间 (SOP: 1s)
    max_load_duration_s: float = 2.0          # 最大允许通电时间 (SOP: ≤2s)
    rest_between_loads_s: float = 2.0         # 多档位测试时的恢复间隔 (s)
    ocv_min_v: Optional[float] = None         # 可选: 开路电压下限 (V)
    ocv_max_v: Optional[float] = None         # 可选: 开路电压上限 (V)
    vload_min_v: Optional[float] = None       # 可选: 负载电压下限 (V)
    ri_max_ohm: Optional[float] = None        # 可选: 内阻上限 (Ω)

    def validate(self) -> Tuple[bool, str]:
        mode = self.load_mode.upper()
        if mode not in ("CC", "CR"):
            return False, f"不支持的负载模式: {self.load_mode}（仅支持 CC / CR）"
        if not self.load_values:
            return False, "请至少输入一个负载值"
        for v in self.load_values:
            if not math.isfinite(v) or v <= 0:
                return False, f"负载值必须大于 0: {v}"
        if self.load_delay_s < 0:
            return False, "加载延迟时间不能为负数"
        if self.max_load_duration_s <= 0:
            return False, "最大通电时间必须大于 0"
        if self.load_delay_s >= self.max_load_duration_s:
            return False, "加载延迟时间必须小于最大通电时间"
        if self.rest_between_loads_s < 0:
            return False, "恢复间隔不能为负数"
        if (
            self.ocv_min_v is not None
            and self.ocv_max_v is not None
            and self.ocv_min_v >= self.ocv_max_v
        ):
            return False, "OCV 下限必须小于上限"
        return True, ""


@dataclass
class MeasurementRecord:
    """单次内阻测量记录"""
    sample_id: str
    step_index: int
    timestamp: str
    load_mode: str
    load_setting: str
    v_idle: float
    v_load: float
    i_load_ma: float
    delta_v_mv: float
    r_internal_ohm: Optional[float]
    load_duration_s: float
    status: str           # "PASS", "WARN", "FAIL"
    note: str = ""

    @property
    def r_internal_mohm(self) -> Optional[float]:
        if self.r_internal_ohm is None:
            return None
        return self.r_internal_ohm * 1000.0


def parse_load_values(text: str) -> List[float]:
    """解析逗号/空格/分号分隔的负载值列表，如 '30, 60, 100' -> [30.0, 60.0, 100.0]"""
    cleaned = text.replace("，", ",").replace(";", ",").replace("；", ",")
    parts = [p.strip() for p in cleaned.split(",") if p.strip()]
    if not parts:
        raise ValueError("请输入有效的负载数值")
    values = []
    for p in parts:
        val = float(p)
        if not math.isfinite(val) or val <= 0:
            raise ValueError(f"负载值必须为正数: {p}")
        values.append(val)
    return values


def compute_multi_load_summary(records: List[MeasurementRecord]) -> Optional[dict]:
    """针对同一颗电池的多档位测量计算一致性汇总（SOP 6.2.4 p.20）"""
    valid = [r for r in records if r.r_internal_ohm is not None and math.isfinite(r.r_internal_ohm)]
    if len(valid) < 2:
        return None
    ris = [r.r_internal_ohm for r in valid]
    mean_ri = sum(ris) / len(ris)
    spread_ri = max(ris) - min(ris)

    # 相邻档位差分内阻 ΔV / ΔI (SOP 6.2.4: difference of voltages / difference of currents)
    pairwise_ris = []
    for a, b in zip(valid, valid[1:]):
        di_a = (b.i_load_ma - a.i_load_ma) / 1000.0
        if abs(di_a) > 1e-6:
            pairwise_ris.append((a.v_load - b.v_load) / di_a)

    return {
        "count": len(valid),
        "mean_ri_ohm": mean_ri,
        "spread_ri_ohm": spread_ri,
        "pairwise_ri_ohm": pairwise_ris,
    }


class InternalResistanceTester:
    """
    基于 VusionGroup QAA SOP 6.2.4 (Figure 8) 的锂电池直流内阻自动测试引擎。

    硬件拓扑：
    - DMM6500: 直接并联在电池两端，测 V_idle 与 V_load
    - Keysight 34461A: 串联在电子负载回路中，测 I_load
    - IT8811: 电子负载（CC 恒流或 CR 恒阻），严格按 1s 延迟、≤2s 断开执行脉冲加载
    """

    def __init__(
        self,
        controller,
        clock: Callable[[], float] = time.perf_counter,
        sleeper: Callable[[float], None] = time.sleep,
    ):
        self.controller = controller
        self._clock = clock
        self._sleep = sleeper

    def _sleep_cancellable(
        self,
        duration_s: float,
        should_stop: Optional[Callable[[], bool]] = None,
        slice_s: float = 0.02,
    ) -> bool:
        """可中断等待。返回 True 表示正常完成，False 表示被中断。"""
        if duration_s <= 0:
            return True
        deadline = self._clock() + duration_s
        while True:
            if should_stop and should_stop():
                return False
            remaining = deadline - self._clock()
            if remaining <= 0:
                return True
            self._sleep(min(slice_s, remaining))

    def measure_ocv(self) -> Tuple[bool, float, float, str]:
        """
        SOP 6.2.2 单次开路电压 (OCV) 测量。
        确保电子负载断开，使用 DMM6500 快速读取电池端电压。
        返回: (success, v_oc, duration_s, message)
        """
        if not self.controller.dmm6500_connected:
            return False, 0.0, 0.0, "DMM6500 未连接"

        if self.controller.it8811_connected:
            self.controller.set_load_input(False, fast=True)

        t0 = self._clock()
        ok, val = self.controller.get_voltage()
        duration = self._clock() - t0
        if not ok:
            return False, 0.0, duration, f"读取开路电压失败: {val}"

        try:
            v_oc = float(val)
        except (ValueError, TypeError):
            return False, 0.0, duration, f"开路电压解析失败: {val}"

        return True, v_oc, duration, f"V_oc = {v_oc:.4f} V (耗时 {duration:.2f}s)"

    def run_test(
        self,
        sample_id: str,
        config: TestConfig,
        on_progress: Optional[Callable[[str], None]] = None,
        on_step_result: Optional[Callable[[MeasurementRecord], None]] = None,
        should_stop: Optional[Callable[[], bool]] = None,
    ) -> Tuple[bool, List[MeasurementRecord], str]:
        """
        执行完整 SOP 6.2.4 内阻测试流程（支持单档位或多档位负载）。
        任何异常或中断都会在 finally 中立即断开 IT8811 负载。
        """
        def progress(msg: str):
            logging.info(f"[IR Test {sample_id}] {msg}")
            if on_progress:
                on_progress(msg)

        valid, err = config.validate()
        if not valid:
            return False, [], err

        if not (
            self.controller.it8811_connected
            and self.controller.dmm6500_connected
            and self.controller.keysight_34461a_connected
        ):
            return False, [], "请确保 IT8811、DMM6500、Keysight 34461A 三台设备均已连接"

        records: List[MeasurementRecord] = []
        mode = config.load_mode.upper()

        # 1. 安全起见，先确保负载处于断开状态，并切换至目标模式
        progress("初始化电子负载（确保断开并设置模式）...")
        ok, msg = self.controller.set_load_input(False, fast=True)
        if not ok:
            return False, [], f"断开负载失败: {msg}"

        ok, msg = self.controller.set_load_mode(mode)
        if not ok:
            return False, [], f"切换负载模式({mode})失败: {msg}"

        total_steps = len(config.load_values)

        for idx, load_val in enumerate(config.load_values, start=1):
            if should_stop and should_stop():
                return False, records, "测试已手动停止"

            load_label = f"{load_val:g} mA" if mode == "CC" else f"{load_val:g} Ω"
            step_prefix = f"[{idx}/{total_steps} | {load_label}]"

            # 2. 设定负载值（此时负载仍处于 OFF 状态）
            progress(f"{step_prefix} 设定负载值 {load_label}...")
            if mode == "CC":
                ok, msg = self.controller.set_load_current(load_val / 1000.0)
            else:
                ok, msg = self.controller.set_resistance(f"{load_val:g}")
            if not ok:
                return False, records, f"设定负载值失败: {msg}"

            # 3. 测量空载开路电压 V_idle (0 mA)
            progress(f"{step_prefix} 测量空载电压 V_idle...")
            ok_v, v_idle_raw = self.controller.get_voltage()
            if not ok_v:
                return False, records, f"读取空载电压 V_idle 失败: {v_idle_raw}"
            try:
                v_idle = float(v_idle_raw)
            except (ValueError, TypeError):
                return False, records, f"空载电压解析失败: {v_idle_raw}"

            if should_stop and should_stop():
                return False, records, "测试已手动停止"

            # 4. 施加直流负载，等待 load_delay_s (默认 1.0s)，并行读取 V_load 和 I_load，立即断开负载
            progress(f"{step_prefix} 施加负载并等待 {config.load_delay_s:.2f}s...")
            t_on = self._clock()
            ok_on, msg_on = self.controller.set_load_input(True, fast=True)
            if not ok_on:
                return False, records, f"开启负载失败: {msg_on}"

            aborted = False
            meas = None
            try:
                # 精确等待到 t_on + load_delay_s
                remaining_delay = (t_on + config.load_delay_s) - self._clock()
                if remaining_delay > 0:
                    if not self._sleep_cancellable(remaining_delay, should_stop):
                        aborted = True

                if not aborted:
                    progress(f"{step_prefix} 读取负载电压 V_load 与电流 I_load...")
                    meas = self.controller.measure_voltage_and_current(timeout=2.0)
            finally:
                # SOP 6.2.4 关键安全要求：测量后立即断开负载（不晚于通电后 2s）
                self.controller.set_load_input(False, fast=True)
                t_off = self._clock()

            load_duration = t_off - t_on

            if aborted:
                return False, records, "测试已手动停止（负载已立即断开）"

            v_ok, v_load_or_err = meas["voltage"]
            i_ok, i_load_or_err = meas["current"]

            if not v_ok:
                return False, records, f"读取负载电压 V_load 失败: {v_load_or_err}"
            if not i_ok:
                return False, records, f"读取负载电流 I_load 失败: {i_load_or_err}"

            v_load = float(v_load_or_err)
            i_load_a = float(i_load_or_err)
            i_load_ma = i_load_a * 1000.0
            delta_v_v = v_idle - v_load
            delta_v_mv = delta_v_v * 1000.0

            # 5. 计算内阻与判定状态
            notes: List[str] = []
            status = "PASS"

            if i_load_a <= 1e-6:
                r_internal = None
                status = "FAIL"
                if i_load_a < -1e-6:
                    notes.append("电流为负(请检查34461A接线极性)")
                else:
                    notes.append("电流过小/开路(≤1µA)")
            else:
                r_internal = delta_v_v / i_load_a
                if r_internal <= 0:
                    status = "WARN"
                    notes.append("压降≤0(请检查接触/接线)")

            # SOP 6.2.4 时序校验
            if load_duration > config.max_load_duration_s:
                if status == "PASS":
                    status = "WARN"
                notes.append(f"通电超时({load_duration:.2f}s>{config.max_load_duration_s:.1f}s)")

            # 可选 SOP 7.2 规格上下限判定
            if config.ocv_min_v is not None and v_idle < config.ocv_min_v:
                status = "FAIL"
                notes.append(f"V_idle<{config.ocv_min_v}V")
            if config.ocv_max_v is not None and v_idle > config.ocv_max_v:
                status = "FAIL"
                notes.append(f"V_idle>{config.ocv_max_v}V")
            if config.vload_min_v is not None and v_load < config.vload_min_v:
                status = "FAIL"
                notes.append(f"V_load<{config.vload_min_v}V")
            if (
                config.ri_max_ohm is not None
                and r_internal is not None
                and r_internal > config.ri_max_ohm
            ):
                status = "FAIL"
                notes.append(f"Ri>{config.ri_max_ohm}Ω")

            record = MeasurementRecord(
                sample_id=sample_id,
                step_index=idx,
                timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                load_mode=mode,
                load_setting=load_label,
                v_idle=v_idle,
                v_load=v_load,
                i_load_ma=i_load_ma,
                delta_v_mv=delta_v_mv,
                r_internal_ohm=r_internal,
                load_duration_s=load_duration,
                status=status,
                note="; ".join(notes),
            )
            records.append(record)
            if on_step_result:
                on_step_result(record)

            ri_str = f"{r_internal:.4f} Ω" if r_internal is not None else "N/A"
            progress(
                f"{step_prefix} 完成: V_idle={v_idle:.4f}V, V_load={v_load:.4f}V, "
                f"I={i_load_ma:.3f}mA, Ri={ri_str}, 通电={load_duration:.2f}s"
            )

            # 6. 多档位测试之间等待电池恢复
            if idx < total_steps and config.rest_between_loads_s > 0:
                progress(f"{step_prefix} 电池恢复等待 {config.rest_between_loads_s:.1f}s...")
                if not self._sleep_cancellable(config.rest_between_loads_s, should_stop):
                    return False, records, "测试已手动停止"

        return True, records, "测试完成"
