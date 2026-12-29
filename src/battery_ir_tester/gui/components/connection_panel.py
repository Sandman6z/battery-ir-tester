"""现代化圆角设备连接面板（右上角带 A/B 深浅主题一键切换按钮）。"""
from __future__ import annotations

import logging
import threading
import tkinter as tk
from tkinter import messagebox

import customtkinter as ctk

from ..theme import (
    CTK_COLORS,
    CTK_FONT_BOLD,
    CTK_FONT_SMALL,
    CTK_FONT_TITLE,
    CTK_FONT_UI,
)


def _map_status_color(color: str) -> str | tuple[str, str]:
    c = str(color).lower()
    if c in ("green", "#15803d", "#1b5e20"):
        return CTK_COLORS["success"]
    if c in ("orange", "#e65100", "#b45309", "#c2410c"):
        return CTK_COLORS["warn"]
    if c in ("red", "#c62828", "#b91c1c"):
        return CTK_COLORS["danger"]
    if c in ("gray", "grey"):
        return CTK_COLORS["muted"]
    return color


class _CTkLabelCompat:
    """让旧代码 status_label.config(text=..., foreground=...) 兼容 CTkLabel。"""

    def __init__(self, widget: ctk.CTkLabel):
        self._widget = widget

    def config(self, text=None, foreground=None, **kwargs):
        if text is not None:
            kwargs["text"] = text
        if foreground is not None:
            kwargs["text_color"] = _map_status_color(foreground)
        self._widget.configure(**kwargs)

    configure = config


class ConnectionPanel(ctk.CTkFrame):
    def __init__(
        self,
        master,
        controller,
        on_connect_status_change=None,
        on_rescan=None,
        on_network_check=None,
        on_open_guide=None,
        on_toggle_theme=None,
        theme_mode: str = "dark",
    ):
        super().__init__(
            master,
            fg_color=CTK_COLORS["surface"],
            border_color=CTK_COLORS["border"],
            border_width=1,
            corner_radius=12,
        )
        self.controller = controller
        self.on_connect_status_change = on_connect_status_change
        self.on_rescan = on_rescan
        self.on_network_check = on_network_check
        self.on_open_guide = on_open_guide
        self.on_toggle_theme = on_toggle_theme
        self._theme_mode = theme_mode

        self.device_info = {}
        self.connecting_status = {
            "it8811": False,
            "dmm6500": False,
            "keysight": False,
        }

        self.create_widgets()

    def _set_connecting(self, device_key, is_connecting):
        self.connecting_status[device_key] = is_connecting

    def _theme_btn_text(self) -> str:
        return "☀ 浅色" if self._theme_mode == "dark" else "🌙 深色"

    def set_theme_mode(self, mode: str) -> None:
        self._theme_mode = mode
        self.theme_toggle_btn.configure(text=self._theme_btn_text())

    def create_widgets(self):
        inner = ctk.CTkFrame(self, fg_color="transparent")
        inner.pack(fill="x", padx=14, pady=12)

        # ── 顶部标题栏 + 右上角操作（指南 + 深浅主题切换） ──
        header = ctk.CTkFrame(inner, fg_color="transparent")
        header.pack(fill="x", pady=(0, 8))

        ctk.CTkLabel(
            header,
            text="设备连接",
            font=CTK_FONT_TITLE,
            text_color=CTK_COLORS["text"],
        ).pack(side="left")

        self._status_lbl_widget = ctk.CTkLabel(
            header,
            text="就绪",
            font=CTK_FONT_SMALL,
            text_color=CTK_COLORS["muted"],
        )
        self._status_lbl_widget.pack(side="left", padx=(12, 0))
        self.status_label = _CTkLabelCompat(self._status_lbl_widget)

        self.theme_toggle_btn = ctk.CTkButton(
            header,
            text=self._theme_btn_text(),
            command=self._on_theme_toggle_clicked,
            width=74,
            height=26,
            corner_radius=8,
            font=CTK_FONT_SMALL,
            fg_color=CTK_COLORS["btn_sec"],
            hover_color=CTK_COLORS["btn_sec_hover"],
            border_color=CTK_COLORS["btn_sec_border"],
            border_width=1,
            text_color=CTK_COLORS["text"],
        )
        self.theme_toggle_btn.pack(side="right", padx=(6, 0))

        self.guide_link = ctk.CTkButton(
            header,
            text="连接与组网指南 ?",
            command=self._on_guide_clicked,
            width=120,
            height=26,
            corner_radius=8,
            font=CTK_FONT_SMALL,
            fg_color="transparent",
            hover_color=CTK_COLORS["primary_soft"],
            text_color=CTK_COLORS["primary"],
        )
        self.guide_link.pack(side="right", padx=(6, 0))

        self.net_check_button = ctk.CTkButton(
            header,
            text="网络自检",
            command=self._on_net_check_clicked,
            width=78,
            height=26,
            corner_radius=8,
            font=CTK_FONT_SMALL,
            fg_color=CTK_COLORS["btn_sec"],
            hover_color=CTK_COLORS["btn_sec_hover"],
            border_color=CTK_COLORS["btn_sec_border"],
            border_width=1,
            text_color=CTK_COLORS["text"],
        )
        self.net_check_button.pack(side="right", padx=(6, 0))

        self.rescan_button = ctk.CTkButton(
            header,
            text="重新扫描",
            command=self.rescan_devices,
            width=78,
            height=26,
            corner_radius=8,
            font=CTK_FONT_SMALL,
            fg_color=CTK_COLORS["btn_sec"],
            hover_color=CTK_COLORS["btn_sec_hover"],
            border_color=CTK_COLORS["btn_sec_border"],
            border_width=1,
            text_color=CTK_COLORS["text"],
        )
        self.rescan_button.pack(side="right")

        # ── 三台仪器行（横排紧凑网格） ──
        grid = ctk.CTkFrame(inner, fg_color="transparent")
        grid.pack(fill="x")
        grid.grid_columnconfigure(1, weight=1)

        def _make_row(row_idx: int, label_text: str, connect_cmd):
            ctk.CTkLabel(
                grid,
                text=label_text,
                font=CTK_FONT_UI,
                text_color=CTK_COLORS["muted"],
                width=110,
                anchor="w",
            ).grid(row=row_idx, column=0, padx=(0, 8), pady=3, sticky="w")

            combo = ctk.CTkComboBox(
                grid,
                values=[""],
                height=28,
                corner_radius=7,
                font=CTK_FONT_SMALL,
                fg_color=CTK_COLORS["input_bg"],
                border_color=CTK_COLORS["btn_sec_border"],
                button_color=CTK_COLORS["btn_sec"],
                button_hover_color=CTK_COLORS["btn_sec_hover"],
                text_color=CTK_COLORS["text"],
                dropdown_fg_color=CTK_COLORS["surface"],
                dropdown_text_color=CTK_COLORS["text"],
                dropdown_hover_color=CTK_COLORS["primary_soft"],
            )
            combo.set("")
            combo.grid(row=row_idx, column=1, padx=(0, 8), pady=3, sticky="ew")

            btn = ctk.CTkButton(
                grid,
                text="连接",
                command=connect_cmd,
                width=68,
                height=28,
                corner_radius=7,
                font=CTK_FONT_BOLD,
                fg_color=CTK_COLORS["btn_sec"],
                hover_color=CTK_COLORS["btn_sec_hover"],
                border_color=CTK_COLORS["btn_sec_border"],
                border_width=1,
                text_color=CTK_COLORS["text"],
            )
            btn.grid(row=row_idx, column=2, padx=(0, 10), pady=3)

            st_lbl = ctk.CTkLabel(
                grid,
                text="● 未连接",
                font=CTK_FONT_SMALL,
                text_color=CTK_COLORS["danger"],
                width=74,
                anchor="w",
            )
            st_lbl.grid(row=row_idx, column=3, pady=3, sticky="w")
            return combo, btn, st_lbl

        self.it8811_resource, self.it8811_button, self.it8811_status = _make_row(
            0, "IT8811 负载", self.connect_it8811
        )
        self.dmm6500_resource, self.dmm6500_button, self.dmm6500_status = _make_row(
            1, "DMM6500 电压", self.connect_dmm6500
        )
        self.keysight_resource, self.keysight_button, self.keysight_status = _make_row(
            2, "34461A 电流", self.connect_keysight
        )

    def _on_theme_toggle_clicked(self):
        if self.on_toggle_theme:
            self.on_toggle_theme()

    def _on_net_check_clicked(self):
        if self.on_network_check:
            self.on_network_check()

    def _on_guide_clicked(self):
        if self.on_open_guide:
            self.on_open_guide()

    def set_guide_alert(self, has_issue: bool, tooltip: str = ""):
        if has_issue:
            self.guide_link.configure(
                text="⚠ 连接异常？查看指南",
                text_color=CTK_COLORS["warn"],
            )
        else:
            self.guide_link.configure(
                text="连接与组网指南 ?",
                text_color=CTK_COLORS["primary"],
            )
        if tooltip:
            self._set_tooltip(self.guide_link, tooltip)

    def rescan_devices(self):
        if self.on_rescan:
            self.rescan_button.configure(state="disabled")
            self.status_label.config(text="扫描中...", foreground="orange")
            for attr in ("it8811_status", "dmm6500_status", "keysight_status"):
                lbl = getattr(self, attr, None)
                if lbl:
                    lbl.configure(text="● 扫描中", text_color=CTK_COLORS["warn"])
            self.on_rescan()

    def update_device_list(self, device_list, device_info, it8811_dev, dmm_dev, keysight_dev):
        self.device_info = device_info
        vals = device_list if device_list else [""]
        self.it8811_resource.configure(values=vals)
        self.dmm6500_resource.configure(values=vals)
        self.keysight_resource.configure(values=vals)

        if it8811_dev:
            self.it8811_resource.set(it8811_dev)
        if dmm_dev:
            self.dmm6500_resource.set(dmm_dev)
        if keysight_dev:
            self.keysight_resource.set(keysight_dev)

    # ── 连接与断开逻辑 ──

    def _set_tooltip(self, widget, text):
        if hasattr(widget, "_tooltip") and widget._tooltip:
            widget._tooltip.text = text
        else:
            widget._tooltip = ToolTip(widget, text)

    def _connect_generic(self, key: str, resource_combo, status_lbl, btn, connect_fn, label: str):
        if self.connecting_status[key]:
            return
        selected_text = resource_combo.get()
        if not selected_text:
            messagebox.showwarning("警告", f"请选择 {label} 资源")
            return
        resource = self.device_info.get(selected_text, selected_text)
        self._set_connecting(key, True)
        status_lbl.configure(text="● 连接中", text_color=CTK_COLORS["warn"])
        btn.configure(state="disabled")

        def task():
            try:
                success, msg = connect_fn(resource)
            except Exception as e:
                success, msg = False, str(e)
            self.after(0, lambda: self._on_connect_result(key, status_lbl, btn, success, msg))

        threading.Thread(target=task, daemon=True).start()

    def _disconnect_generic(self, key: str, status_lbl, btn, disconnect_fn):
        status_lbl.configure(text="● 断开中", text_color=CTK_COLORS["warn"])

        def task():
            try:
                success, msg = disconnect_fn()
            except Exception as e:
                success, msg = False, str(e)
            self.after(0, lambda: self._on_disconnect_result(key, status_lbl, btn, success, msg))

        threading.Thread(target=task, daemon=True).start()

    def _on_connect_result(self, key, status_lbl, btn, success, msg):
        self._set_connecting(key, False)
        btn.configure(state="normal")
        if success:
            status_lbl.configure(text="● 已连接", text_color=CTK_COLORS["success"])
            btn.configure(text="断开")
            logging.info(msg)
        else:
            status_lbl.configure(text="● 错误", text_color=CTK_COLORS["danger"])
            self._set_tooltip(status_lbl, msg)
            logging.error(msg)
        if self.on_connect_status_change:
            self.on_connect_status_change(key, success)

    def _on_disconnect_result(self, key, status_lbl, btn, success, msg):
        if success:
            status_lbl.configure(text="● 未连接", text_color=CTK_COLORS["danger"])
            btn.configure(text="连接")
            logging.info(msg)
        else:
            status_lbl.configure(text="● 已连接", text_color=CTK_COLORS["success"])
            messagebox.showerror("错误", msg)
            logging.error(msg)
        if self.on_connect_status_change:
            self.on_connect_status_change(key, not success)

    def connect_it8811(self):
        if self.controller.it8811_connected:
            self._disconnect_generic(
                "it8811", self.it8811_status, self.it8811_button, self.controller.disconnect_it8811
            )
            return
        self._connect_generic(
            "it8811",
            self.it8811_resource,
            self.it8811_status,
            self.it8811_button,
            self.controller.connect_it8811,
            "IT8811",
        )

    def connect_dmm6500(self):
        if self.controller.dmm6500_connected:
            self._disconnect_generic(
                "dmm6500", self.dmm6500_status, self.dmm6500_button, self.controller.disconnect_dmm6500
            )
            return
        self._connect_generic(
            "dmm6500",
            self.dmm6500_resource,
            self.dmm6500_status,
            self.dmm6500_button,
            self.controller.connect_dmm6500,
            "DMM6500",
        )

    def connect_keysight(self):
        if self.controller.keysight_34461a_connected:
            self._disconnect_generic(
                "keysight",
                self.keysight_status,
                self.keysight_button,
                self.controller.disconnect_keysight_34461a,
            )
            return
        self._connect_generic(
            "keysight",
            self.keysight_resource,
            self.keysight_status,
            self.keysight_button,
            self.controller.connect_keysight_34461a,
            "34461A",
        )

    def set_device_status(self, device_key, success, msg=""):
        status_map = {
            "it8811": (self.it8811_status, self.it8811_button, "it8811"),
            "dmm6500": (self.dmm6500_status, self.dmm6500_button, "dmm6500"),
            "keysight_34461a": (self.keysight_status, self.keysight_button, "keysight"),
        }
        cfg = status_map.get(device_key)
        if not cfg:
            return
        status_lbl, button, conn_key = cfg
        if success:
            status_lbl.configure(text="● 已连接", text_color=CTK_COLORS["success"])
            button.configure(text="断开")
        else:
            status_lbl.configure(text="● 错误", text_color=CTK_COLORS["danger"])
            self._set_tooltip(status_lbl, msg)
        self._set_connecting(conn_key, False)
        button.configure(state="normal")

    def on_scan_complete(self, success=True, message="扫描完成", show_guide_hint=None):
        self.rescan_button.configure(state="normal")
        self.status_label.config(text=message, foreground="green" if success else "red")
        if show_guide_hint is None:
            show_guide_hint = not success
        self.set_guide_alert(show_guide_hint, message if show_guide_hint else "")


class ToolTip:
    """简单悬停提示组件"""

    def __init__(self, widget, text):
        self.widget = widget
        self.text = text
        self.tip_window = None
        widget.bind("<Enter>", self.show, add="+")
        widget.bind("<Leave>", self.hide, add="+")
        widget.bind("<ButtonPress>", self.hide, add="+")

    def show(self, event=None):
        if self.tip_window or not self.text:
            return
        x = self.widget.winfo_rootx() + 20
        y = self.widget.winfo_rooty() + 20
        self.tip_window = tw = tk.Toplevel(self.widget)
        tw.wm_overrideredirect(True)
        tw.wm_geometry(f"+{x}+{y}")
        label = tk.Label(
            tw,
            text=self.text,
            justify=tk.LEFT,
            background="#1E293B",
            foreground="#E2E8F0",
            relief=tk.SOLID,
            borderwidth=1,
            padx=6,
            pady=4,
            wraplength=300,
        )
        label.pack()

    def hide(self, event=None):
        if self.tip_window:
            self.tip_window.destroy()
            self.tip_window = None
