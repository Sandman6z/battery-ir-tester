"""现代化 CustomTkinter 基础内阻测试控制面板（SOP 6.2.4）。"""
from __future__ import annotations

import re
import tkinter as tk
from typing import Callable, Optional, Tuple

import customtkinter as ctk

from ...config import Config
from ...measurement.internal_resistance import TestConfig, parse_load_values
from ..theme import (
    CTK_COLORS,
    CTK_FONT_BOLD,
    CTK_FONT_SMALL,
    CTK_FONT_UI,
)


def _map_status_color(color: str) -> str | tuple[str, str]:
    c = str(color).lower()
    if c in ("#1b5e20", "#15803d", "green"):
        return CTK_COLORS["success"]
    if c in ("#e65100", "#b45309", "orange"):
        return CTK_COLORS["warn"]
    if c in ("#c62828", "#b91c1c", "red"):
        return CTK_COLORS["danger"]
    if c in ("#1565c0", "#2563eb"):
        return CTK_COLORS["primary"]
    return color


class ControlPanel(ctk.CTkFrame):
    """锂电池内阻测试参数配置与控制面板（SOP 6.2.4）。"""

    MODE_OPTIONS = {
        "CR (恒阻 Ω)": "CR",
        "CC (恒流 mA)": "CC",
    }

    def __init__(self, master, controller):
        super().__init__(master, fg_color="transparent")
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

    def _entry(self, parent, textvariable, width=90) -> ctk.CTkEntry:
        return ctk.CTkEntry(
            parent,
            textvariable=textvariable,
            width=width,
            height=28,
            corner_radius=7,
            font=CTK_FONT_SMALL,
            fg_color=CTK_COLORS["input_bg"],
            border_color=CTK_COLORS["btn_sec_border"],
            text_color=CTK_COLORS["text"],
        )

    def _combo(self, parent, textvariable, values, width=140, command=None) -> ctk.CTkComboBox:
        return ctk.CTkComboBox(
            parent,
            variable=textvariable,
            values=values,
            width=width,
            height=28,
            corner_radius=7,
            state="readonly",
            font=CTK_FONT_SMALL,
            fg_color=CTK_COLORS["input_bg"],
            border_color=CTK_COLORS["btn_sec_border"],
            button_color=CTK_COLORS["btn_sec"],
            button_hover_color=CTK_COLORS["btn_sec_hover"],
            text_color=CTK_COLORS["text"],
            dropdown_fg_color=CTK_COLORS["surface"],
            dropdown_text_color=CTK_COLORS["text"],
            dropdown_hover_color=CTK_COLORS["primary_soft"],
            command=command,
        )

    def create_widgets(self):
        # ── 第 1 行：样品编号 & SOP 电池预设 ──
        row1 = ctk.CTkFrame(self, fg_color="transparent")
        row1.pack(fill="x", pady=3)

        ctk.CTkLabel(row1, text="样品编号:", font=CTK_FONT_UI, text_color=CTK_COLORS["muted"]).pack(side="left", padx=(0, 4))
        self.sample_id_var = tk.StringVar(value=f"{Config.BATTERY_SAMPLE_PREFIX}-001")
        self.sample_id_entry = self._entry(row1, self.sample_id_var, width=120)
        self.sample_id_entry.pack(side="left", padx=(0, 8))

        self.auto_inc_var = tk.BooleanVar(value=True)
        self.auto_inc_check = ctk.CTkCheckBox(
            row1,
            text="测完自动递增",
            variable=self.auto_inc_var,
            font=CTK_FONT_SMALL,
            text_color=CTK_COLORS["text"],
            checkbox_width=18,
            checkbox_height=18,
            corner_radius=5,
        )
        self.auto_inc_check.pack(side="left", padx=(0, 16))

        ctk.CTkLabel(row1, text="SOP 电池预设:", font=CTK_FONT_UI, text_color=CTK_COLORS["muted"]).pack(side="left", padx=(0, 4))
        self.preset_var = tk.StringVar(value="自定义")
        self.preset_combo = self._combo(
            row1,
            self.preset_var,
            list(Config.BATTERY_PRESETS.keys()),
            width=260,
            command=self._on_preset_selected,
        )
        self.preset_combo.pack(side="left")

        # ── 第 2 行：负载模式、负载值与时序参数 ──
        row2 = ctk.CTkFrame(self, fg_color="transparent")
        row2.pack(fill="x", pady=3)

        ctk.CTkLabel(row2, text="负载模式:", font=CTK_FONT_UI, text_color=CTK_COLORS["muted"]).pack(side="left", padx=(0, 4))
        default_mode_label = next(
            (k for k, v in self.MODE_OPTIONS.items() if v == Config.BATTERY_DEFAULT_LOAD_MODE),
            "CR (恒阻 Ω)",
        )
        self.mode_var = tk.StringVar(value=default_mode_label)
        self.mode_combo = self._combo(
            row2,
            self.mode_var,
            list(self.MODE_OPTIONS.keys()),
            width=120,
            command=self._on_mode_changed,
        )
        self.mode_combo.pack(side="left", padx=(0, 12))

        default_load_text = "负载电阻 (Ω):" if Config.BATTERY_DEFAULT_LOAD_MODE == "CR" else "负载电流 (mA):"
        self.load_label = ctk.CTkLabel(row2, text=default_load_text, font=CTK_FONT_UI, text_color=CTK_COLORS["muted"])
        self.load_label.pack(side="left", padx=(0, 4))
        self.load_values_var = tk.StringVar(value=Config.BATTERY_DEFAULT_LOAD_VALUES)
        self.load_values_entry = self._entry(row2, self.load_values_var, width=110)
        self.load_values_entry.pack(side="left", padx=(0, 4))
        ctk.CTkLabel(row2, text="(多档逗号分隔)", font=CTK_FONT_SMALL, text_color=CTK_COLORS["muted"]).pack(side="left", padx=(0, 12))

        ctk.CTkLabel(row2, text="延迟(s):", font=CTK_FONT_UI, text_color=CTK_COLORS["muted"]).pack(side="left", padx=(0, 3))
        self.delay_var = tk.StringVar(value=str(Config.BATTERY_LOAD_DELAY_S))
        self.delay_entry = self._entry(row2, self.delay_var, width=54)
        self.delay_entry.pack(side="left", padx=(0, 10))

        ctk.CTkLabel(row2, text="最大通电(s):", font=CTK_FONT_UI, text_color=CTK_COLORS["muted"]).pack(side="left", padx=(0, 3))
        self.max_dur_var = tk.StringVar(value=str(Config.BATTERY_MAX_LOAD_DURATION_S))
        self.max_dur_entry = self._entry(row2, self.max_dur_var, width=54)
        self.max_dur_entry.pack(side="left", padx=(0, 10))

        ctk.CTkLabel(row2, text="多档间隔(s):", font=CTK_FONT_UI, text_color=CTK_COLORS["muted"]).pack(side="left", padx=(0, 3))
        self.rest_var = tk.StringVar(value=str(Config.BATTERY_REST_BETWEEN_LOADS_S))
        self.rest_entry = self._entry(row2, self.rest_var, width=54)
        self.rest_entry.pack(side="left")

        # ── 第 3 行：可选合格判定限值 (SOP 7.2) ──
        row3 = ctk.CTkFrame(self, fg_color="transparent")
        row3.pack(fill="x", pady=3)

        ctk.CTkLabel(row3, text="判定限值(可选):", font=CTK_FONT_UI, text_color=CTK_COLORS["muted"]).pack(side="left", padx=(0, 8))

        for lbl_txt, attr_var, attr_ent in (
            ("OCV下限(V):", "ocv_min_var", "ocv_min_entry"),
            ("OCV上限(V):", "ocv_max_var", "ocv_max_entry"),
            ("V_load下限(V):", "vload_min_var", "vload_min_entry"),
            ("Ri上限(Ω):", "ri_max_var", "ri_max_entry"),
        ):
            ctk.CTkLabel(row3, text=lbl_txt, font=CTK_FONT_SMALL, text_color=CTK_COLORS["muted"]).pack(side="left", padx=(0, 3))
            var = tk.StringVar(value="")
            ent = self._entry(row3, var, width=64)
            ent.pack(side="left", padx=(0, 10))
            setattr(self, attr_var, var)
            setattr(self, attr_ent, ent)

        # ── 第 4 行：操作按钮与状态提示 ──
        row4 = ctk.CTkFrame(self, fg_color="transparent")
        row4.pack(fill="x", pady=(8, 2))

        self.start_btn = ctk.CTkButton(
            row4,
            text="▶ 开始测内阻",
            command=self._handle_start_stop,
            width=136,
            height=34,
            corner_radius=8,
            font=CTK_FONT_BOLD,
            fg_color=CTK_COLORS["primary"],
            hover_color=CTK_COLORS["primary_hover"],
            text_color="#FFFFFF",
        )
        self.start_btn.pack(side="left", padx=(0, 8))

        self.ocv_btn = ctk.CTkButton(
            row4,
            text="测开路电压 (OCV)",
            command=self._handle_ocv,
            width=136,
            height=34,
            corner_radius=8,
            font=CTK_FONT_UI,
            fg_color=CTK_COLORS["btn_sec"],
            hover_color=CTK_COLORS["btn_sec_hover"],
            border_color=CTK_COLORS["btn_sec_border"],
            border_width=1,
            text_color=CTK_COLORS["text"],
        )
        self.ocv_btn.pack(side="left", padx=(0, 8))

        self.force_off_btn = ctk.CTkButton(
            row4,
            text="强制断开负载",
            command=self._handle_force_off,
            width=116,
            height=34,
            corner_radius=8,
            font=CTK_FONT_BOLD,
            fg_color=CTK_COLORS["danger_bg"],
            hover_color=CTK_COLORS["btn_sec_hover"],
            border_color=CTK_COLORS["danger"],
            border_width=1,
            text_color=CTK_COLORS["danger"],
        )
        self.force_off_btn.pack(side="left", padx=(0, 12))

        self.status_var = tk.StringVar(
            value="就绪：请连接三台设备并接好电池（DMM6500并电池两端，34461A串IT8811）"
        )
        self.status_label = ctk.CTkLabel(
            row4,
            textvariable=self.status_var,
            font=CTK_FONT_SMALL,
            text_color=CTK_COLORS["primary"],
            anchor="w",
        )
        self.status_label.pack(side="left", fill="x", expand=True)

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

    def _on_mode_changed(self, _value=None):
        mode = self.MODE_OPTIONS.get(self.mode_var.get(), "CC")
        self.load_label.configure(text="负载电流 (mA):" if mode == "CC" else "负载电阻 (Ω):")

    def _on_preset_selected(self, preset_name=None):
        name = preset_name or self.preset_var.get()
        preset = Config.BATTERY_PRESETS.get(name)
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

    def set_status(self, text: str, color: str = "#2563EB"):
        self.status_var.set(text)
        self.status_label.configure(text_color=_map_status_color(color))

    def refresh_theme(self, _mode: Optional[str] = None):
        """CTk 使用双色元组自动切换，保留接口兼容 MainWindow。"""
        pass

    def set_testing_state(self, testing: bool):
        self._is_testing = testing
        state = "disabled" if testing else "normal"
        for w in self._param_widgets:
            if isinstance(w, ctk.CTkComboBox):
                w.configure(state="disabled" if testing else "readonly")
            else:
                w.configure(state=state)

        if testing:
            self.start_btn.configure(
                text="■ 停止测试",
                state="normal",
                fg_color=CTK_COLORS["warn_bg"],
                hover_color=CTK_COLORS["btn_sec_hover"],
                border_color=CTK_COLORS["warn"],
                border_width=1,
                text_color=CTK_COLORS["warn"],
            )
            self.ocv_btn.configure(state="disabled")
        else:
            self.start_btn.configure(
                text="▶ 开始测内阻",
                fg_color=CTK_COLORS["primary"],
                hover_color=CTK_COLORS["primary_hover"],
                border_width=0,
                text_color="#FFFFFF",
            )

    def update_button_states(
        self,
        it8811_connected: bool,
        dmm6500_connected: bool,
        keysight_connected: bool,
    ):
        all_connected = it8811_connected and dmm6500_connected and keysight_connected
        if not self._is_testing:
            self.start_btn.configure(state="normal" if all_connected else "disabled")
            self.ocv_btn.configure(state="normal" if dmm6500_connected else "disabled")
        self.force_off_btn.configure(state="normal" if it8811_connected else "disabled")
