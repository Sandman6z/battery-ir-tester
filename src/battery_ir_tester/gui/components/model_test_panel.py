"""现代化 CustomTkinter 型号专项测试控制面板（当前内置 CP583083，可扩展更多型号）。"""
from __future__ import annotations

import re
import tkinter as tk
from typing import Callable, Optional

import customtkinter as ctk

from ...measurement.model_profiles import (
    BatteryModelProfile,
    get_model_profile,
    list_model_ids,
)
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


class ModelTestPanel(ctk.CTkFrame):
    """按电池型号专项规则执行稳态内阻、脉冲内阻与去钝化放电监测的面板。"""

    def __init__(self, master, controller):
        super().__init__(master, fg_color="transparent")
        self.controller = controller
        self._is_testing = False
        self._active_action: Optional[str] = None

        self._on_start_steady: Optional[Callable[[], None]] = None
        self._on_start_pulse: Optional[Callable[[], None]] = None
        self._on_start_depass: Optional[Callable[[], None]] = None
        self._on_stop_test: Optional[Callable[[], None]] = None
        self._on_force_off: Optional[Callable[[], None]] = None

        self.create_widgets()
        self._refresh_rule_summary()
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

    def _combo(self, parent, textvariable, values, width=120, command=None) -> ctk.CTkComboBox:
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
        # ── 第 1 行：型号、温度、样品编号、隔离确认 ──
        row1 = ctk.CTkFrame(self, fg_color="transparent")
        row1.pack(fill="x", pady=3)

        ctk.CTkLabel(row1, text="电池型号:", font=CTK_FONT_UI, text_color=CTK_COLORS["muted"]).pack(side="left", padx=(0, 4))
        model_ids = list_model_ids()
        self.model_var = tk.StringVar(value=model_ids[0] if model_ids else "")
        self.model_combo = self._combo(
            row1, self.model_var, model_ids, width=124, command=self._on_model_changed
        )
        self.model_combo.pack(side="left", padx=(0, 12))

        ctk.CTkLabel(row1, text="温度:", font=CTK_FONT_UI, text_color=CTK_COLORS["muted"]).pack(side="left", padx=(0, 4))
        self.temp_var = tk.StringVar(value="常温")
        self.temp_combo = self._combo(
            row1,
            self.temp_var,
            ["常温", "0℃"],
            width=82,
            command=lambda _v: self._refresh_rule_summary(),
        )
        self.temp_combo.pack(side="left", padx=(0, 12))

        ctk.CTkLabel(row1, text="样品编号:", font=CTK_FONT_UI, text_color=CTK_COLORS["muted"]).pack(side="left", padx=(0, 4))
        self.sample_id_var = tk.StringVar(value="CP583083-001")
        self.sample_id_entry = self._entry(row1, self.sample_id_var, width=136)
        self.sample_id_entry.pack(side="left", padx=(0, 8))

        self.auto_inc_var = tk.BooleanVar(value=True)
        self.auto_inc_check = ctk.CTkCheckBox(
            row1,
            text="自动递增",
            variable=self.auto_inc_var,
            font=CTK_FONT_SMALL,
            text_color=CTK_COLORS["text"],
            checkbox_width=18,
            checkbox_height=18,
            corner_radius=5,
        )
        self.auto_inc_check.pack(side="left", padx=(0, 14))

        self.isolated_var = tk.BooleanVar(value=False)
        self.isolated_check = ctk.CTkCheckBox(
            row1,
            text="已确认样品隔离（不同电池或间隔≥1h）",
            variable=self.isolated_var,
            font=CTK_FONT_SMALL,
            text_color=CTK_COLORS["text"],
            checkbox_width=18,
            checkbox_height=18,
            corner_radius=5,
        )
        self.isolated_check.pack(side="left")

        # ── 第 2 行：脉冲与去钝化可调参数 ──
        row2 = ctk.CTkFrame(self, fg_color="transparent")
        row2.pack(fill="x", pady=3)

        ctk.CTkLabel(row2, text="脉冲次数(≥5):", font=CTK_FONT_UI, text_color=CTK_COLORS["muted"]).pack(side="left", padx=(0, 4))
        self.pulse_count_var = tk.StringVar(value="5")
        self.pulse_count_entry = self._entry(row2, self.pulse_count_var, width=56)
        self.pulse_count_entry.pack(side="left", padx=(0, 14))

        ctk.CTkLabel(row2, text="去钝化电流(mA):", font=CTK_FONT_UI, text_color=CTK_COLORS["muted"]).pack(side="left", padx=(0, 4))
        self.depass_ma_var = tk.StringVar(value="150")
        self.depass_ma_entry = self._entry(row2, self.depass_ma_var, width=68)
        self.depass_ma_entry.pack(side="left", padx=(0, 6))
        self.depass_hint_label = ctk.CTkLabel(
            row2,
            text="(100~200 mA，可串联多节)",
            font=CTK_FONT_SMALL,
            text_color=CTK_COLORS["muted"],
        )
        self.depass_hint_label.pack(side="left")

        # ── 第 3 行：操作按钮与状态 ──
        row3 = ctk.CTkFrame(self, fg_color="transparent")
        row3.pack(fill="x", pady=(6, 4))

        self.steady_btn = ctk.CTkButton(
            row3,
            text="▶ 稳态内阻",
            command=self._handle_steady,
            width=118,
            height=34,
            corner_radius=8,
            font=CTK_FONT_BOLD,
            fg_color=CTK_COLORS["primary"],
            hover_color=CTK_COLORS["primary_hover"],
            text_color="#FFFFFF",
        )
        self.steady_btn.pack(side="left", padx=(0, 8))

        self.pulse_btn = ctk.CTkButton(
            row3,
            text="▶ 脉冲内阻 (≥5次)",
            command=self._handle_pulse,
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
        self.pulse_btn.pack(side="left", padx=(0, 8))

        self.depass_btn = ctk.CTkButton(
            row3,
            text="▶ 去钝化放电",
            command=self._handle_depass,
            width=118,
            height=34,
            corner_radius=8,
            font=CTK_FONT_UI,
            fg_color=CTK_COLORS["btn_sec"],
            hover_color=CTK_COLORS["btn_sec_hover"],
            border_color=CTK_COLORS["btn_sec_border"],
            border_width=1,
            text_color=CTK_COLORS["text"],
        )
        self.depass_btn.pack(side="left", padx=(0, 8))

        self.stop_btn = ctk.CTkButton(
            row3,
            text="■ 停止",
            command=self._handle_stop,
            width=76,
            height=34,
            corner_radius=8,
            font=CTK_FONT_BOLD,
            state="disabled",
            fg_color=CTK_COLORS["warn_bg"],
            hover_color=CTK_COLORS["btn_sec_hover"],
            border_color=CTK_COLORS["warn"],
            border_width=1,
            text_color=CTK_COLORS["warn"],
        )
        self.stop_btn.pack(side="left", padx=(0, 8))

        self.force_off_btn = ctk.CTkButton(
            row3,
            text="强制断开负载",
            command=self._handle_force_off,
            width=112,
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

        self.status_var = tk.StringVar(value="就绪：请选择测试温度并确认样品已去钝化/隔离")
        self.status_label = ctk.CTkLabel(
            row3,
            textvariable=self.status_var,
            font=CTK_FONT_SMALL,
            text_color=CTK_COLORS["primary"],
            anchor="w",
        )
        self.status_label.pack(side="left", fill="x", expand=True)

        # ── 第 4 行：当前型号规则摘要卡片 ──
        rule_box = ctk.CTkFrame(
            self,
            fg_color=CTK_COLORS["surface_alt"],
            border_color=CTK_COLORS["border"],
            border_width=1,
            corner_radius=8,
        )
        rule_box.pack(fill="x", pady=(4, 0))

        self.rule_var = tk.StringVar(value="")
        ctk.CTkLabel(
            rule_box,
            textvariable=self.rule_var,
            font=CTK_FONT_SMALL,
            text_color=CTK_COLORS["muted"],
            justify="left",
            anchor="w",
            wraplength=980,
        ).pack(fill="x", padx=10, pady=6)

        self._param_widgets = [
            self.model_combo,
            self.temp_combo,
            self.sample_id_entry,
            self.auto_inc_check,
            self.isolated_check,
            self.pulse_count_entry,
            self.depass_ma_entry,
        ]

    # ── 回调绑定 ──

    def set_callbacks(
        self,
        on_start_steady: Callable[[], None],
        on_start_pulse: Callable[[], None],
        on_start_depass: Callable[[], None],
        on_stop_test: Callable[[], None],
        on_force_off: Callable[[], None],
    ):
        self._on_start_steady = on_start_steady
        self._on_start_pulse = on_start_pulse
        self._on_start_depass = on_start_depass
        self._on_stop_test = on_stop_test
        self._on_force_off = on_force_off

    def _handle_steady(self):
        if self._on_start_steady:
            self._on_start_steady()

    def _handle_pulse(self):
        if self._on_start_pulse:
            self._on_start_pulse()

    def _handle_depass(self):
        if self._on_start_depass:
            self._on_start_depass()

    def _handle_stop(self):
        if self._on_stop_test:
            self._on_stop_test()

    def _handle_force_off(self):
        if self._on_force_off:
            self._on_force_off()

    # ── 型号规则联动 ──

    def get_selected_profile(self) -> Optional[BatteryModelProfile]:
        return get_model_profile(self.model_var.get())

    def get_temperature(self) -> str:
        return self.temp_var.get()

    def get_sample_id(self) -> str:
        sid = self.sample_id_var.get().strip()
        if not sid:
            raise ValueError("请输入样品编号")
        return sid

    def get_pulse_count(self) -> int:
        profile = self.get_selected_profile()
        min_p = profile.pulse.min_pulses if profile and profile.pulse else 5
        try:
            val = int(self.pulse_count_var.get().strip())
        except ValueError:
            raise ValueError("脉冲次数必须是整数")
        if val < min_p:
            raise ValueError(f"脉冲次数不能少于 {min_p} 次")
        return val

    def get_depass_current_ma(self) -> float:
        profile = self.get_selected_profile()
        try:
            val = float(self.depass_ma_var.get().strip())
        except ValueError:
            raise ValueError("去钝化电流必须是有效数字")
        if profile and profile.depassivation:
            spec = profile.depassivation
            if not (spec.min_current_ma <= val <= spec.max_current_ma):
                raise ValueError(
                    f"去钝化电流必须在 {spec.min_current_ma:g}~{spec.max_current_ma:g} mA 范围内"
                )
        return val

    def _on_model_changed(self, _value=None):
        profile = self.get_selected_profile()
        if profile is None:
            return
        self.temp_combo.configure(values=profile.temperatures)
        if self.temp_var.get() not in profile.temperatures:
            self.temp_var.set(profile.temperatures[0])
        if profile.pulse:
            self.pulse_count_var.set(str(profile.pulse.min_pulses))
        if profile.depassivation:
            self.depass_ma_var.set(f"{profile.depassivation.default_current_ma:g}")
            self.depass_hint_label.configure(
                text=f"({profile.depassivation.min_current_ma:g}~{profile.depassivation.max_current_ma:g} mA，可串联多节)"
            )
        self.sample_id_var.set(f"{profile.model_id}-001")
        self._refresh_rule_summary()

    def _refresh_rule_summary(self):
        profile = self.get_selected_profile()
        if profile is None:
            self.rule_var.set("")
            return
        temp = self.temp_var.get()
        lines = []
        if profile.steady_state:
            s = profile.steady_state
            lines.append(
                f"• 稳态内阻：{s.current_ma:g} mA 恒流放电 {s.duration_s:g} s，最后 {s.sample_window_s:g} s 读数记录"
            )
        if profile.pulse:
            p = profile.pulse
            rest_s = profile.get_rest_interval_s(temp)
            lines.append(
                f"• 脉冲内阻：{p.current_ma:g} mA 恒流放电 {p.pulse_duration_s * 1000:g} ms，"
                f"≥{p.min_pulses} 次，当前[{temp}]间隔 {rest_s / 60:g} 分钟（需示波器保存含前后段的完整波形）"
            )
        if profile.depassivation:
            d = profile.depassivation
            lines.append(
                f"• 去钝化：{d.min_current_ma:g}~{d.max_current_ma:g} mA 放电至电压下降并回升稳定，静置 {d.rest_after_min} 后再测"
            )
        if profile.cell_isolation_note:
            lines.append(f"• 注意：{profile.cell_isolation_note}")
        self.rule_var.set("\n".join(lines))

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

    def set_testing_state(self, testing: bool, action: Optional[str] = None):
        self._is_testing = testing
        self._active_action = action if testing else None
        state = "disabled" if testing else "normal"
        for w in self._param_widgets:
            if isinstance(w, ctk.CTkComboBox):
                w.configure(state="disabled" if testing else "readonly")
            else:
                w.configure(state=state)

        if testing:
            self.steady_btn.configure(state="disabled")
            self.pulse_btn.configure(state="disabled")
            self.depass_btn.configure(state="disabled")
            self.stop_btn.configure(state="normal")
        else:
            self.stop_btn.configure(state="disabled")

    def update_button_states(
        self,
        it8811_connected: bool,
        dmm6500_connected: bool,
        keysight_connected: bool,
    ):
        all_connected = it8811_connected and dmm6500_connected and keysight_connected
        if not self._is_testing:
            state = "normal" if all_connected else "disabled"
            self.steady_btn.configure(state=state)
            self.pulse_btn.configure(state=state)
            self.depass_btn.configure(state=state)
        self.force_off_btn.configure(state="normal" if it8811_connected else "disabled")
