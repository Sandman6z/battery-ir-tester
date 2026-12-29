import re
import tkinter as tk
from tkinter import ttk
from typing import Callable, Optional, Tuple

from ...config import Config
from ...measurement.internal_resistance import TestConfig, parse_load_values
from ..theme import COLORS, DANGER_OUTLINE_BTN, PRIMARY_BTN, WARN_BTN


class ControlPanel(ttk.LabelFrame):
    """锂电池内阻测试参数配置与控制面板（SOP 6.2.4）"""

    MODE_OPTIONS = {
        "CR (恒阻 Ω)": "CR",
        "CC (恒流 mA)": "CC",
    }

    def __init__(self, master, controller):
        super().__init__(master, text="锂电池内阻测试控制 (SOP 6.2.4)", padding="10")
        self.controller = controller
        self._is_testing = False

        self._on_start_test: Optional[Callable[[], None]] = None
        self._on_stop_test: Optional[Callable[[], None]] = None
        self._on_measure_ocv: Optional[Callable[[], None]] = None
        self._on_force_off: Optional[Callable[[], None]] = None

        self.create_widgets()
        self.update_button_states(
            it8811_connected=False,
            dmm6500_connected=False,
            keysight_connected=False,
        )

    def create_widgets(self):
        # ── 第 1 行：样品编号 & SOP 电池预设 ──
        row1 = ttk.Frame(self)
        row1.pack(fill=tk.X, pady=3)

        ttk.Label(row1, text="样品编号:").pack(side=tk.LEFT, padx=(0, 4))
        self.sample_id_var = tk.StringVar(value=f"{Config.BATTERY_SAMPLE_PREFIX}-001")
        self.sample_id_entry = ttk.Entry(row1, textvariable=self.sample_id_var, width=14)
        self.sample_id_entry.pack(side=tk.LEFT, padx=(0, 6))

        self.auto_inc_var = tk.BooleanVar(value=True)
        self.auto_inc_check = ttk.Checkbutton(
            row1, text="测完自动递增", variable=self.auto_inc_var
        )
        self.auto_inc_check.pack(side=tk.LEFT, padx=(0, 16))

        ttk.Label(row1, text="SOP 电池预设:").pack(side=tk.LEFT, padx=(0, 4))
        self.preset_var = tk.StringVar(value="自定义")
        self.preset_combo = ttk.Combobox(
            row1,
            textvariable=self.preset_var,
            values=list(Config.BATTERY_PRESETS.keys()),
            state="readonly",
            width=30,
        )
        self.preset_combo.pack(side=tk.LEFT, padx=(0, 6))
        self.preset_combo.bind("<<ComboboxSelected>>", self._on_preset_selected)

        # ── 第 2 行：负载模式、负载值与时序参数 ──
        row2 = ttk.Frame(self)
        row2.pack(fill=tk.X, pady=3)

        ttk.Label(row2, text="负载模式:").pack(side=tk.LEFT, padx=(0, 4))
        default_mode_label = next(
            (k for k, v in self.MODE_OPTIONS.items() if v == Config.BATTERY_DEFAULT_LOAD_MODE),
            "CR (恒阻 Ω)",
        )
        self.mode_var = tk.StringVar(value=default_mode_label)
        self.mode_combo = ttk.Combobox(
            row2,
            textvariable=self.mode_var,
            values=list(self.MODE_OPTIONS.keys()),
            state="readonly",
            width=13,
        )
        self.mode_combo.pack(side=tk.LEFT, padx=(0, 10))
        self.mode_combo.bind("<<ComboboxSelected>>", self._on_mode_changed)

        default_load_text = "负载电阻 (Ω):" if Config.BATTERY_DEFAULT_LOAD_MODE == "CR" else "负载电流 (mA):"
        self.load_label = ttk.Label(row2, text=default_load_text)
        self.load_label.pack(side=tk.LEFT, padx=(0, 4))
        self.load_values_var = tk.StringVar(value=Config.BATTERY_DEFAULT_LOAD_VALUES)
        self.load_values_entry = ttk.Entry(row2, textvariable=self.load_values_var, width=16)
        self.load_values_entry.pack(side=tk.LEFT, padx=(0, 4))
        ttk.Label(row2, text="(多档用逗号分隔)", foreground="#666666").pack(
            side=tk.LEFT, padx=(0, 12)
        )

        ttk.Label(row2, text="加载延迟(s):").pack(side=tk.LEFT, padx=(0, 3))
        self.delay_var = tk.StringVar(value=str(Config.BATTERY_LOAD_DELAY_S))
        self.delay_entry = ttk.Entry(row2, textvariable=self.delay_var, width=6)
        self.delay_entry.pack(side=tk.LEFT, padx=(0, 10))

        ttk.Label(row2, text="最大通电(s):").pack(side=tk.LEFT, padx=(0, 3))
        self.max_dur_var = tk.StringVar(value=str(Config.BATTERY_MAX_LOAD_DURATION_S))
        self.max_dur_entry = ttk.Entry(row2, textvariable=self.max_dur_var, width=6)
        self.max_dur_entry.pack(side=tk.LEFT, padx=(0, 10))

        ttk.Label(row2, text="多档间隔(s):").pack(side=tk.LEFT, padx=(0, 3))
        self.rest_var = tk.StringVar(value=str(Config.BATTERY_REST_BETWEEN_LOADS_S))
        self.rest_entry = ttk.Entry(row2, textvariable=self.rest_var, width=6)
        self.rest_entry.pack(side=tk.LEFT)

        # ── 第 3 行：可选合格判定限值 (SOP 7.2) ──
        row3 = ttk.Frame(self)
        row3.pack(fill=tk.X, pady=3)

        ttk.Label(row3, text="判定限值(可选):").pack(side=tk.LEFT, padx=(0, 8))

        ttk.Label(row3, text="OCV下限(V):").pack(side=tk.LEFT, padx=(0, 3))
        self.ocv_min_var = tk.StringVar(value="")
        self.ocv_min_entry = ttk.Entry(row3, textvariable=self.ocv_min_var, width=7)
        self.ocv_min_entry.pack(side=tk.LEFT, padx=(0, 10))

        ttk.Label(row3, text="OCV上限(V):").pack(side=tk.LEFT, padx=(0, 3))
        self.ocv_max_var = tk.StringVar(value="")
        self.ocv_max_entry = ttk.Entry(row3, textvariable=self.ocv_max_var, width=7)
        self.ocv_max_entry.pack(side=tk.LEFT, padx=(0, 10))

        ttk.Label(row3, text="V_load下限(V):").pack(side=tk.LEFT, padx=(0, 3))
        self.vload_min_var = tk.StringVar(value="")
        self.vload_min_entry = ttk.Entry(row3, textvariable=self.vload_min_var, width=7)
        self.vload_min_entry.pack(side=tk.LEFT, padx=(0, 10))

        ttk.Label(row3, text="内阻Ri上限(Ω):").pack(side=tk.LEFT, padx=(0, 3))
        self.ri_max_var = tk.StringVar(value="")
        self.ri_max_entry = ttk.Entry(row3, textvariable=self.ri_max_var, width=7)
        self.ri_max_entry.pack(side=tk.LEFT)

        # ── 第 4 行：操作按钮与状态提示 ──
        row4 = ttk.Frame(self)
        row4.pack(fill=tk.X, pady=(8, 2))

        self.start_btn = tk.Button(
            row4,
            text="▶ 开始测内阻",
            command=self._handle_start_stop,
            padx=16,
            pady=6,
            **PRIMARY_BTN,
        )
        self.start_btn.pack(side=tk.LEFT, padx=(0, 10))

        self.ocv_btn = ttk.Button(
            row4,
            text="测开路电压 (OCV)",
            command=self._handle_ocv,
        )
        self.ocv_btn.pack(side=tk.LEFT, padx=(0, 10))

        self.force_off_btn = tk.Button(
            row4,
            text="强制断开负载",
            command=self._handle_force_off,
            padx=12,
            pady=5,
            **DANGER_OUTLINE_BTN,
        )
        self.force_off_btn.pack(side=tk.LEFT, padx=(0, 14))

        self.status_var = tk.StringVar(value="就绪：请连接三台设备并接好电池（DMM6500并电池两端，34461A串IT8811）")
        self.status_label = ttk.Label(
            row4, textvariable=self.status_var, foreground=COLORS["primary"]
        )
        self.status_label.pack(side=tk.LEFT, fill=tk.X, expand=True)

        self._param_widgets = [
            self.sample_id_entry,
            self.auto_inc_check,
            self.preset_combo,
            self.mode_combo,
            self.load_values_entry,
            self.delay_entry,
            self.max_dur_entry,
            self.rest_entry,
            self.ocv_min_entry,
            self.ocv_max_entry,
            self.vload_min_entry,
            self.ri_max_entry,
        ]

    # ── 回调绑定 ──

    def set_callbacks(
        self,
        on_start_test: Callable[[], None],
        on_stop_test: Callable[[], None],
        on_measure_ocv: Callable[[], None],
        on_force_off: Callable[[], None],
    ):
        self._on_start_test = on_start_test
        self._on_stop_test = on_stop_test
        self._on_measure_ocv = on_measure_ocv
        self._on_force_off = on_force_off

    def _handle_start_stop(self):
        if self._is_testing:
            if self._on_stop_test:
                self._on_stop_test()
        else:
            if self._on_start_test:
                self._on_start_test()

    def _handle_ocv(self):
        if self._on_measure_ocv:
            self._on_measure_ocv()

    def _handle_force_off(self):
        if self._on_force_off:
            self._on_force_off()

    # ── 交互逻辑 ──

    def _on_mode_changed(self, _event=None):
        mode = self.MODE_OPTIONS.get(self.mode_var.get(), "CC")
        if mode == "CC":
            self.load_label.config(text="负载电流 (mA):")
        else:
            self.load_label.config(text="负载电阻 (Ω):")

    def _on_preset_selected(self, _event=None):
        preset_name = self.preset_var.get()
        preset = Config.BATTERY_PRESETS.get(preset_name)
        if not preset:
            return
        mode = preset.get("mode", "CC")
        for label, code in self.MODE_OPTIONS.items():
            if code == mode:
                self.mode_var.set(label)
                break
        self._on_mode_changed()
        self.load_values_var.set(str(preset.get("loads", "30")))
        self.ocv_min_var.set(str(preset["ocv_min"]) if preset.get("ocv_min") is not None else "")
        self.ocv_max_var.set(str(preset["ocv_max"]) if preset.get("ocv_max") is not None else "")
        self.vload_min_var.set(str(preset["vload_min"]) if preset.get("vload_min") is not None else "")

    @staticmethod
    def _parse_optional_float(text: str, field_name: str) -> Optional[float]:
        s = text.strip()
        if not s:
            return None
        try:
            return float(s)
        except ValueError:
            raise ValueError(f"{field_name} 必须是有效数字: {s}")

    def build_test_config(self) -> Tuple[str, TestConfig]:
        """从界面读取并校验测试参数，返回 (sample_id, TestConfig)"""
        sample_id = self.sample_id_var.get().strip()
        if not sample_id:
            raise ValueError("请输入样品编号")

        mode = self.MODE_OPTIONS.get(self.mode_var.get(), "CC")
        load_values = parse_load_values(self.load_values_var.get())

        try:
            delay_s = float(self.delay_var.get().strip())
        except ValueError:
            raise ValueError("加载延迟时间必须是有效数字")

        try:
            max_dur_s = float(self.max_dur_var.get().strip())
        except ValueError:
            raise ValueError("最大通电时间必须是有效数字")

        try:
            rest_s = float(self.rest_var.get().strip())
        except ValueError:
            raise ValueError("多档恢复间隔必须是有效数字")

        ocv_min = self._parse_optional_float(self.ocv_min_var.get(), "OCV 下限")
        ocv_max = self._parse_optional_float(self.ocv_max_var.get(), "OCV 上限")
        vload_min = self._parse_optional_float(self.vload_min_var.get(), "V_load 下限")
        ri_max = self._parse_optional_float(self.ri_max_var.get(), "内阻 Ri 上限")

        cfg = TestConfig(
            load_mode=mode,
            load_values=load_values,
            load_delay_s=delay_s,
            max_load_duration_s=max_dur_s,
            rest_between_loads_s=rest_s,
            ocv_min_v=ocv_min,
            ocv_max_v=ocv_max,
            vload_min_v=vload_min,
            ri_max_ohm=ri_max,
        )
        ok, err = cfg.validate()
        if not ok:
            raise ValueError(err)

        return sample_id, cfg

    def increment_sample_id(self):
        """如果勾选了自动递增，则将样品编号末尾数字 +1（如 DUT-001 -> DUT-002）"""
        if not self.auto_inc_var.get():
            return
        current = self.sample_id_var.get().strip()
        match = re.search(r"(\d+)$", current)
        if match:
            num_str = match.group(1)
            next_num = str(int(num_str) + 1).zfill(len(num_str))
            self.sample_id_var.set(current[: match.start()] + next_num)
        elif current:
            self.sample_id_var.set(f"{current}-2")

    def set_status(self, text: str, color: str = "#1565C0"):
        self.status_var.set(text)
        self.status_label.config(foreground=color)

    def set_testing_state(self, testing: bool):
        """切换测试中/空闲状态"""
        self._is_testing = testing
        widget_state = tk.DISABLED if testing else tk.NORMAL
        for w in self._param_widgets:
            if isinstance(w, ttk.Combobox):
                w.config(state=tk.DISABLED if testing else "readonly")
            else:
                w.config(state=widget_state)

        if testing:
            self.start_btn.config(
                text="■ 停止测试",
                state=tk.NORMAL,
                **{k: WARN_BTN[k] for k in ("bg", "fg", "activebackground", "activeforeground", "highlightthickness", "highlightbackground")},
            )
            self.ocv_btn.config(state=tk.DISABLED)
        else:
            self.start_btn.config(
                text="▶ 开始测内阻",
                **{k: PRIMARY_BTN[k] for k in ("bg", "fg", "activebackground", "activeforeground")},
                highlightthickness=0,
            )

    def update_button_states(
        self,
        it8811_connected: bool,
        dmm6500_connected: bool,
        keysight_connected: bool,
    ):
        """根据三台设备连接状态更新按钮可用性"""
        all_connected = it8811_connected and dmm6500_connected and keysight_connected
        if not self._is_testing:
            self.start_btn.config(state=tk.NORMAL if all_connected else tk.DISABLED)
            self.ocv_btn.config(state=tk.NORMAL if dmm6500_connected else tk.DISABLED)
        self.force_off_btn.config(state=tk.NORMAL if it8811_connected else tk.DISABLED)
