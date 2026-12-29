"""4 格实时 KPI 读数条（V_idle / V_load / I_load / 内阻 Ri）。"""
from __future__ import annotations

import customtkinter as ctk

from ..theme import CTK_COLORS, CTK_FONT_KPI, CTK_FONT_SMALL


class KPIBar(ctk.CTkFrame):
    """圆角 4 格大字号实时测量指标栏。"""

    def __init__(self, master):
        super().__init__(master, fg_color="transparent")
        self._value_labels: dict[str, ctk.CTkLabel] = {}

        metrics = [
            ("v_idle", "空载电压 V_idle", "V", CTK_COLORS["text"]),
            ("v_load", "负载电压 V_load", "V", CTK_COLORS["text"]),
            ("i_load", "负载电流 I_load", "mA", CTK_COLORS["primary"]),
            ("ri", "电池内阻 Ri", "Ω", CTK_COLORS["metric"]),
        ]

        for idx, (key, title, unit, color) in enumerate(metrics):
            self.grid_columnconfigure(idx, weight=1, uniform="kpi")
            card = ctk.CTkFrame(
                self,
                fg_color=CTK_COLORS["surface"],
                border_color=CTK_COLORS["border"],
                border_width=1,
                corner_radius=12,
            )
            pad_l = 0 if idx == 0 else 5
            pad_r = 0 if idx == len(metrics) - 1 else 5
            card.grid(row=0, column=idx, sticky="ew", padx=(pad_l, pad_r))

            inner = ctk.CTkFrame(card, fg_color="transparent")
            inner.pack(fill="x", padx=14, pady=10)

            top = ctk.CTkFrame(inner, fg_color="transparent")
            top.pack(fill="x")
            ctk.CTkLabel(
                top,
                text=title,
                font=CTK_FONT_SMALL,
                text_color=CTK_COLORS["muted"],
            ).pack(side="left")
            ctk.CTkLabel(
                top,
                text=unit,
                font=CTK_FONT_SMALL,
                text_color=CTK_COLORS["muted"],
            ).pack(side="right")

            val_label = ctk.CTkLabel(
                inner,
                text="--",
                font=CTK_FONT_KPI,
                text_color=color,
                anchor="w",
            )
            val_label.pack(fill="x", pady=(2, 0))
            self._value_labels[key] = val_label

    def update_values(
        self,
        v_idle: float | None = None,
        v_load: float | None = None,
        i_load_ma: float | None = None,
        ri_ohm: float | None = None,
    ) -> None:
        if v_idle is not None:
            self._value_labels["v_idle"].configure(text=f"{v_idle:.4f}")
        if v_load is not None:
            self._value_labels["v_load"].configure(text=f"{v_load:.4f}")
        if i_load_ma is not None:
            self._value_labels["i_load"].configure(text=f"{i_load_ma:.2f}")
        if ri_ohm is not None:
            self._value_labels["ri"].configure(text=f"{ri_ohm:.4f}")

    def reset(self) -> None:
        for lbl in self._value_labels.values():
            lbl.configure(text="--")
