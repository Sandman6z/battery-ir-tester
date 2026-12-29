"""型号专项测试执行引擎（稳态内阻 / 脉冲内阻 / 去钝化）。

安全红线与基础 SOP 引擎一致：
- 任何退出路径（完成 / 异常 / 急停）都必须在 finally 中调用 set_load_input(False, fast=True) 立即断载。
- 测量结果复用 MeasurementRecord，直接兼容现有 DataManager、DataPanel 与 CSV 导出。
"""
from datetime import datetime
import logging
import time
from typing import Callable, List, Optional, Tuple

from .internal_resistance import MeasurementRecord
from .model_profiles import BatteryModelProfile


class ModelProfileTestRunner:
    """按 BatteryModelProfile 执行专项测试"""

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

    def _check_devices_ready(self) -> Tuple[bool, str]:
        if not (
            self.controller.it8811_connected
            and self.controller.dmm6500_connected
            and self.controller.keysight_34461a_connected
        ):
            return False, "请确保 IT8811、DMM6500、Keysight 34461A 三台设备均已连接"
        return True, ""

    def run_steady_state_test(
        self,
        sample_id: str,
        profile: BatteryModelProfile,
        temperature: str,
        on_progress: Optional[Callable[[str], None]] = None,
        on_step_result: Optional[Callable[[MeasurementRecord], None]] = None,
        should_stop: Optional[Callable[[], bool]] = None,
    ) -> Tuple[bool, List[MeasurementRecord], str]:
        """执行稳态内阻测试（例如 CP583083: CC 800 mA 放电 10 s，在最后 1 s 读数记录）"""
        spec = profile.steady_state
        if spec is None:
            return False, [], f"型号 {profile.model_id} 未配置稳态内阻测试规则"

        def progress(msg: str):
            logging.info(f"[{profile.model_id} Steady {sample_id} | {temperature}] {msg}")
            if on_progress:
                on_progress(msg)

        ok, err = self._check_devices_ready()
        if not ok:
            return False, [], err

        progress("初始化电子负载（断载并切换至 CC 模式）...")
        ok, msg = self.controller.set_load_input(False, fast=True)
        if not ok:
            return False, [], f"断开负载失败: {msg}"

        ok, msg = self.controller.set_load_mode("CC")
        if not ok:
            return False, [], f"切换负载模式(CC)失败: {msg}"

        ok, msg = self.controller.set_load_current(spec.current_ma / 1000.0)
        if not ok:
            return False, [], f"设定放电电流失败: {msg}"

        progress("测量空载电压 V_idle...")
        ok_v, v_idle_raw = self.controller.get_voltage()
        if not ok_v:
            return False, [], f"读取空载电压失败: {v_idle_raw}"
        try:
            v_idle = float(v_idle_raw)
        except (ValueError, TypeError):
            return False, [], f"空载电压解析失败: {v_idle_raw}"

        if should_stop and should_stop():
            return False, [], "测试已手动停止"

        progress(
            f"开始稳态放电 {spec.current_ma:g} mA / {spec.duration_s:g} s "
            f"（最后 {spec.sample_window_s:g} s 采样）..."
        )
        v_samples: List[float] = []
        i_samples_a: List[float] = []
        aborted = False

        t_on = self._clock()
        ok_on, msg_on = self.controller.set_load_input(True, fast=True)
        if not ok_on:
            return False, [], f"开启负载失败: {msg_on}"

        try:
            wait_before_window = max(0.0, spec.duration_s - spec.sample_window_s)
            elapsed = self._clock() - t_on
            rem_pre = wait_before_window - elapsed
            # 分段等待并更新进度倒计时
            while rem_pre > 0:
                if should_stop and should_stop():
                    aborted = True
                    break
                step = min(0.5, rem_pre)
                if not self._sleep_cancellable(step, should_stop):
                    aborted = True
                    break
                elapsed = self._clock() - t_on
                rem_pre = wait_before_window - elapsed
                if rem_pre > 0:
                    progress(
                        f"稳态放电中 {elapsed:.1f} / {spec.duration_s:.1f} s "
                        f"({spec.current_ma:g} mA)..."
                    )

            if not aborted:
                progress(f"进入最后 {spec.sample_window_s:g} s 读数窗口...")
                window_end = t_on + spec.duration_s
                while True:
                    if should_stop and should_stop():
                        aborted = True
                        break
                    meas = self.controller.measure_voltage_and_current(timeout=2.0)
                    v_ok, v_val = meas["voltage"]
                    i_ok, i_val = meas["current"]
                    if v_ok and i_ok:
                        v_samples.append(float(v_val))
                        i_samples_a.append(float(i_val))
                    remaining = window_end - self._clock()
                    if remaining <= 0:
                        break
                    if not self._sleep_cancellable(
                        min(spec.sample_interval_s, remaining), should_stop
                    ):
                        aborted = True
                        break
        finally:
            self.controller.set_load_input(False, fast=True)
            t_off = self._clock()

        load_duration = t_off - t_on
        if aborted:
            return False, [], "测试已手动停止（负载已立即断开）"

        if not v_samples or not i_samples_a:
            return False, [], "最后 1 s 采样窗口内未获取到有效电压/电流读数"

        v_load = sum(v_samples) / len(v_samples)
        i_load_a = sum(i_samples_a) / len(i_samples_a)
        i_load_ma = i_load_a * 1000.0
        delta_v_v = v_idle - v_load
        delta_v_mv = delta_v_v * 1000.0

        notes: List[str] = [
            f"{profile.model_id} 稳态",
            f"温度:{temperature}",
            f"窗口采样:{len(v_samples)}点均值",
        ]
        status = "PASS"

        if i_load_a <= 1e-6:
            r_internal = None
            status = "FAIL"
            notes.append("电流过小/开路或极性反接")
        else:
            r_internal = delta_v_v / i_load_a
            if r_internal <= 0:
                status = "WARN"
                notes.append("压降≤0(请检查接触/接线)")

        if load_duration > spec.max_duration_s:
            if status == "PASS":
                status = "WARN"
            notes.append(f"通电超时({load_duration:.2f}s>{spec.max_duration_s:.1f}s)")

        record = MeasurementRecord(
            sample_id=sample_id,
            step_index=1,
            timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            load_mode="CC",
            load_setting=f"{spec.current_ma:g} mA / {spec.duration_s:g}s",
            v_idle=v_idle,
            v_load=v_load,
            i_load_ma=i_load_ma,
            delta_v_mv=delta_v_mv,
            r_internal_ohm=r_internal,
            load_duration_s=load_duration,
            status=status,
            note="; ".join(notes),
        )
        if on_step_result:
            on_step_result(record)

        ri_str = f"{r_internal:.4f} Ω" if r_internal is not None else "N/A"
        progress(
            f"完成稳态内阻: V_idle={v_idle:.4f}V, V_load={v_load:.4f}V, "
            f"I={i_load_ma:.2f}mA, Ri={ri_str}, 通电={load_duration:.2f}s"
        )
        return True, [record], "稳态内阻测试完成"

    def run_pulse_sequence(
        self,
        sample_id: str,
        profile: BatteryModelProfile,
        temperature: str,
        pulse_count: Optional[int] = None,
        rest_interval_override_s: Optional[float] = None,
        on_progress: Optional[Callable[[str], None]] = None,
        on_step_result: Optional[Callable[[MeasurementRecord], None]] = None,
        should_stop: Optional[Callable[[], bool]] = None,
    ) -> Tuple[bool, List[MeasurementRecord], str]:
        """执行脉冲内阻测试序列（例如 CP583083: CC 1 A / 200 ms，≥5 次，常温 2min / 0℃ 5min）。

        注意：规则要求脉冲阶段用示波器保存完整波形（200 ms + 前后段）。
        本引擎负责精准触发脉冲序列、记录每次脉冲前后的开路电压回位情况，以及提供万用表参考读数。
        """
        spec = profile.pulse
        if spec is None:
            return False, [], f"型号 {profile.model_id} 未配置脉冲内阻测试规则"

        total_pulses = pulse_count if pulse_count is not None else spec.min_pulses
        if total_pulses < spec.min_pulses:
            return False, [], f"脉冲次数不能少于 {spec.min_pulses} 次"

        rest_s = (
            rest_interval_override_s
            if rest_interval_override_s is not None
            else profile.get_rest_interval_s(temperature)
        )
        if rest_s < 0:
            return False, [], "脉冲间隔时间不能为负数"

        def progress(msg: str):
            logging.info(f"[{profile.model_id} Pulse {sample_id} | {temperature}] {msg}")
            if on_progress:
                on_progress(msg)

        ok, err = self._check_devices_ready()
        if not ok:
            return False, [], err

        progress("初始化电子负载（断载并切换至 CC 模式）...")
        ok, msg = self.controller.set_load_input(False, fast=True)
        if not ok:
            return False, [], f"断开负载失败: {msg}"

        ok, msg = self.controller.set_load_mode("CC")
        if not ok:
            return False, [], f"切换负载模式(CC)失败: {msg}"

        ok, msg = self.controller.set_load_current(spec.current_ma / 1000.0)
        if not ok:
            return False, [], f"设定脉冲电流失败: {msg}"

        records: List[MeasurementRecord] = []
        initial_ocv: Optional[float] = None

        for idx in range(1, total_pulses + 1):
            if should_stop and should_stop():
                return False, records, "脉冲测试已手动停止"

            prefix = f"[脉冲 {idx}/{total_pulses} | {temperature}]"
            progress(f"{prefix} 测量脉冲前开路电压 V_idle...")
            ok_v, v_idle_raw = self.controller.get_voltage()
            if not ok_v:
                return False, records, f"读取空载电压失败: {v_idle_raw}"
            try:
                v_idle = float(v_idle_raw)
            except (ValueError, TypeError):
                return False, records, f"空载电压解析失败: {v_idle_raw}"

            if initial_ocv is None:
                initial_ocv = v_idle

            ocv_diff_mv = (initial_ocv - v_idle) * 1000.0

            progress(f"{prefix} 触发 {spec.current_ma:g} mA / {spec.pulse_duration_s * 1000:g} ms 脉冲...")
            t_on = self._clock()
            ok_on, msg_on = self.controller.set_load_input(True, fast=True)
            if not ok_on:
                return False, records, f"开启负载失败: {msg_on}"

            aborted = False
            meas = None
            try:
                # 尽早尝试读取脉冲末段电压/电流（作为参考值），同时严格在 200ms 左右断开
                rem = (t_on + spec.pulse_duration_s) - self._clock()
                if rem > 0:
                    if not self._sleep_cancellable(rem, should_stop, slice_s=0.005):
                        aborted = True
                if not aborted:
                    meas = self.controller.measure_voltage_and_current(timeout=1.5)
            finally:
                self.controller.set_load_input(False, fast=True)
                t_off = self._clock()

            load_duration = t_off - t_on
            if aborted:
                return False, records, "脉冲测试已手动停止（负载已立即断开）"

            v_ok, v_load_raw = meas["voltage"]
            i_ok, i_load_raw = meas["current"]

            if not v_ok or not i_ok:
                return False, records, f"读取脉冲末段参数失败: V={v_load_raw}, I={i_load_raw}"

            v_load = float(v_load_raw)
            i_load_a = float(i_load_raw)
            i_load_ma = i_load_a * 1000.0
            delta_v_v = v_idle - v_load
            delta_v_mv = delta_v_v * 1000.0

            notes: List[str] = [
                f"{profile.model_id} 脉冲{idx}/{total_pulses}",
                f"温度:{temperature}",
                f"OCV回位差:{ocv_diff_mv:+.1f}mV",
            ]
            if spec.require_oscilloscope:
                notes.append("万用表参考值(请以示波器完整波形为准)")

            status = "PASS"
            if i_load_a <= 1e-6:
                r_internal = None
                status = "FAIL"
                notes.append("电流过小/开路或极性反接")
            else:
                r_internal = delta_v_v / i_load_a
                if r_internal <= 0:
                    status = "WARN"
                    notes.append("压降≤0")

            if idx > 1 and abs(ocv_diff_mv) > spec.ocv_recovery_tolerance_mv:
                if status == "PASS":
                    status = "WARN"
                notes.append(f"OCV未完全回位(>{spec.ocv_recovery_tolerance_mv:g}mV)")

            record = MeasurementRecord(
                sample_id=sample_id,
                step_index=idx,
                timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                load_mode="CC",
                load_setting=f"{spec.current_ma:g} mA / {spec.pulse_duration_s * 1000:g}ms",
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

            # 脉冲间隔等待（最后一次脉冲后无需等待）
            if idx < total_pulses and rest_s > 0:
                rem_rest = rest_s
                while rem_rest > 0:
                    if should_stop and should_stop():
                        return False, records, "脉冲测试已手动停止"
                    step = min(1.0, rem_rest)
                    progress(
                        f"{prefix} 间隔恢复等待 {rem_rest:.0f} / {rest_s:.0f} s"
                        f"（请确认示波器波形已保存）..."
                    )
                    if not self._sleep_cancellable(step, should_stop):
                        return False, records, "脉冲测试已手动停止"
                    rem_rest -= step

        return True, records, f"脉冲测试完成（共 {total_pulses} 次）"

    def run_depassivation(
        self,
        profile: BatteryModelProfile,
        current_ma: float,
        on_sample: Optional[Callable[[float, float, float], None]] = None,
        on_progress: Optional[Callable[[str], None]] = None,
        should_stop: Optional[Callable[[], bool]] = None,
    ) -> Tuple[bool, List[Tuple[float, float, float]], str]:
        """执行去钝化恒流放电监测（例如 CP583083: 100~200 mA，观察电压下降并回升稳定）。

        返回: (success, samples[(elapsed_s, v_load, i_ma)], message)
        """
        spec = profile.depassivation
        if spec is None:
            return False, [], f"型号 {profile.model_id} 未配置去钝化规则"

        if not (spec.min_current_ma <= current_ma <= spec.max_current_ma):
            return (
                False,
                [],
                f"去钝化电流需在 {spec.min_current_ma:g}~{spec.max_current_ma:g} mA 范围内",
            )

        def progress(msg: str):
            logging.info(f"[{profile.model_id} Depassivation] {msg}")
            if on_progress:
                on_progress(msg)

        ok, err = self._check_devices_ready()
        if not ok:
            return False, [], err

        progress("初始化电子负载（断载并切换至 CC 模式）...")
        ok, msg = self.controller.set_load_input(False, fast=True)
        if not ok:
            return False, [], f"断开负载失败: {msg}"

        ok, msg = self.controller.set_load_mode("CC")
        if not ok:
            return False, [], f"切换负载模式(CC)失败: {msg}"

        ok, msg = self.controller.set_load_current(current_ma / 1000.0)
        if not ok:
            return False, [], f"设定去钝化电流失败: {msg}"

        samples: List[Tuple[float, float, float]] = []
        progress(f"开始去钝化放电 {current_ma:g} mA（观察电压下降并回升稳定后点击停止）...")

        t_start = self._clock()
        ok_on, msg_on = self.controller.set_load_input(True, fast=True)
        if not ok_on:
            return False, [], f"开启负载失败: {msg_on}"

        stopped_by_user = False
        try:
            while True:
                if should_stop and should_stop():
                    stopped_by_user = True
                    break

                elapsed = self._clock() - t_start
                if elapsed >= spec.max_duration_s:
                    progress(f"已达最大去钝化安全时长 ({spec.max_duration_s:g} s)，自动停止。")
                    break

                meas = self.controller.measure_voltage_and_current(timeout=2.0)
                v_ok, v_val = meas["voltage"]
                i_ok, i_val = meas["current"]
                if v_ok and i_ok:
                    v_f = float(v_val)
                    i_ma = float(i_val) * 1000.0
                    samples.append((elapsed, v_f, i_ma))
                    if on_sample:
                        on_sample(elapsed, v_f, i_ma)
                    progress(
                        f"去钝化中 {elapsed:.0f}s | V={v_f:.4f} V | I={i_ma:.2f} mA"
                        f"（电压回升稳定后请停止并静置 {spec.rest_after_min}）"
                    )

                if not self._sleep_cancellable(spec.sample_interval_s, should_stop):
                    stopped_by_user = True
                    break
        finally:
            self.controller.set_load_input(False, fast=True)

        msg_done = (
            f"去钝化已停止（共采集 {len(samples)} 点，请静置 {spec.rest_after_min} 后再测）"
            if stopped_by_user
            else f"去钝化完成（共采集 {len(samples)} 点，请静置 {spec.rest_after_min} 后再测）"
        )
        return True, samples, msg_done
