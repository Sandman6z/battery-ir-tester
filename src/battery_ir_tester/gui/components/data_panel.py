"""现代化圆角测试记录表格与 SOP 第 6 章统计面板（融合 CustomTkinter 双主题）。"""
from __future__ import annotations

import logging
import tkinter as tk
from tkinter import messagebox, ttk
from typing import Callable, Optional

import customtkinter as ctk

from ...measurement.internal_resistance import MeasurementRecord
from ..theme import (
    CTK_COLORS,
    CTK_FONT_BOLD,
    CTK_FONT_SMALL,
    CTK_FONT_TITLE,
    apply_treeview_theme,
    load_theme_mode,
    pick,
)


class DataPanel(ctk.CTkFrame):
    """锂电池内阻测试结果表格与 SOP 第 6 章实时统计面板。"""

    COLUMNS = (
        ("sample_id", "样品编号", 110),
        ("load_setting", "负载设定", 105),
        ("v_idle", "V_idle (V)", 95),
        ("v_load", "V_load (V)", 95),
        ("i_load", "I_load (mA)", 95),
        ("delta_v", "ΔV (mV)", 85),
        ("ri_ohm", "内阻 Ri (Ω)", 100),
        ("duration", "通电 (s)", 75),
        ("status", "状态", 65),
        ("note", "备注", 210),
        ("timestamp", "测试时间", 145),
    )

    def __init__(
        self,
        master,
        data_manager,
        on_export_csv: Optional[Callable[[], None]] = None,
        theme_mode: Optional[str] = None,
    ):
        super().__init__(
            master,
            fg_color=CTK_COLORS["surface"],
            border_color=CTK_COLORS["border"],
            border_width=1,
            corner_radius=12,
        )
        self.data_manager = data_manager
        self._on_export_csv = on_export_csv
        self._theme_mode = theme_mode or load_theme_mode()

        self.create_widgets()
        self.refresh_theme(self._theme_mode)
        self.refresh_statistics()

    def create_widgets(self):
        inner = ctk.CTkFrame(self, fg_color="transparent")
        inner.pack(fill="both", expand=True, padx=14, pady=12)

        # ── 顶部栏：标题 + 操作按钮 ──
        header = ctk.CTkFrame(inner, fg_color="transparent")
        header.pack(fill="x", pady=(0, 8))

        ctk.CTkLabel(
            header,
            text="测试记录与 SOP 统计汇总",
            font=CTK_FONT_TITLE,
            text_color=CTK_COLORS["text"],
        ).pack(side="left")

        self.clear_data_button = ctk.CTkButton(
            header,
            text="清除全部",
            command=self.confirm_clear_data,
            width=80,
            height=28,
            corner_radius=7,
            font=CTK_FONT_SMALL,
            fg_color=CTK_COLORS["danger_bg"],
            hover_color=CTK_COLORS["btn_sec_hover"],
            border_color=CTK_COLORS["danger"],
            border_width=1,
            text_color=CTK_COLORS["danger"],
        )
        self.clear_data_button.pack(side="right", padx=(6, 0))

        self.delete_btn = ctk.CTkButton(
            header,
            text="删除选中行",
            command=self.delete_selected,
            width=86,
            height=28,
            corner_radius=7,
            font=CTK_FONT_SMALL,
            fg_color=CTK_COLORS["btn_sec"],
            hover_color=CTK_COLORS["btn_sec_hover"],
            border_color=CTK_COLORS["btn_sec_border"],
            border_width=1,
            text_color=CTK_COLORS["text"],
        )
        self.delete_btn.pack(side="right", padx=(6, 0))

        self.export_btn = ctk.CTkButton(
            header,
            text="导出 CSV (含统计)",
            command=self._handle_export,
            width=126,
            height=28,
            corner_radius=7,
            font=CTK_FONT_BOLD,
            fg_color=CTK_COLORS["primary"],
            hover_color=CTK_COLORS["primary_hover"],
            text_color="#FFFFFF",
        )
        self.export_btn.pack(side="right")

        # ── 底部 SOP 第 6 章统计摘要条 ──
        stats_card = ctk.CTkFrame(
            inner,
            fg_color=CTK_COLORS["surface_alt"],
            border_color=CTK_COLORS["border"],
            border_width=1,
            corner_radius=8,
        )
        stats_card.pack(side="bottom", fill="x", pady=(8, 0))

        self.stats_var = tk.StringVar(value="暂无有效内阻数据")
        ctk.CTkLabel(
            stats_card,
            textvariable=self.stats_var,
            font=CTK_FONT_SMALL,
            text_color=CTK_COLORS["muted"],
            anchor="w",
        ).pack(fill="x", padx=10, pady=6)

        # ── 表格容器 ──
        table_container = ctk.CTkFrame(
            inner,
            fg_color=CTK_COLORS["surface"],
            border_color=CTK_COLORS["border"],
            border_width=1,
            corner_radius=8,
        )
        table_container.pack(fill="both", expand=True)

        col_ids = tuple(c[0] for c in self.COLUMNS)
        self.tree = ttk.Treeview(
            table_container,
            columns=col_ids,
            show="headings",
            height=6,
            style="DataPanel.Treeview",
            selectmode="browse",
        )

        for col_id, heading, width in self.COLUMNS:
            anchor = tk.W if col_id in ("sample_id", "note") else tk.CENTER
            self.tree.heading(col_id, text=heading)
            self.tree.column(col_id, width=width, minwidth=60, stretch=tk.NO, anchor=anchor)

        vscroll = ttk.Scrollbar(table_container, orient=tk.VERTICAL, command=self.tree.yview)
        hscroll = ttk.Scrollbar(table_container, orient=tk.HORIZONTAL, command=self.tree.xview)
        self.tree.configure(yscrollcommand=vscroll.set, xscrollcommand=hscroll.set)

        self.tree.grid(row=0, column=0, sticky="nsew", padx=(2, 0), pady=(2, 0))
        vscroll.grid(row=0, column=1, sticky="ns", pady=(2, 0), padx=(0, 2))
        hscroll.grid(row=1, column=0, sticky="ew", padx=(2, 0), pady=(0, 2))
        table_container.rowconfigure(0, weight=1)
        table_container.columnconfigure(0, weight=1)

    def refresh_theme(self, mode: Optional[str] = None):
        """切换深/浅主题后同步 Treeview 与状态行标签配色。"""
        if mode is not None:
            self._theme_mode = mode
        apply_treeview_theme(self, self._theme_mode)
        self.tree.tag_configure(
            "PASS",
            foreground=pick("success", self._theme_mode),
            background=pick("success_bg", self._theme_mode),
        )
        self.tree.tag_configure(
            "WARN",
            foreground=pick("warn", self._theme_mode),
            background=pick("warn_bg", self._theme_mode),
        )
        self.tree.tag_configure(
            "FAIL",
            foreground=pick("danger", self._theme_mode),
            background=pick("danger_bg", self._theme_mode),
        )

    def _handle_export(self):
        if self._on_export_csv:
            self._on_export_csv()

    def add_record_row(self, record: MeasurementRecord):
        ri_str = f"{record.r_internal_ohm:.4f}" if record.r_internal_ohm is not None else "N/A"
        values = (
            record.sample_id,
            record.load_setting,
            f"{record.v_idle:.4f}",
            f"{record.v_load:.4f}",
            f"{record.i_load_ma:.3f}",
            f"{record.delta_v_mv:.2f}",
            ri_str,
            f"{record.load_duration_s:.2f}",
            record.status,
            record.note,
            record.timestamp,
        )
        tag = record.status if record.status in ("PASS", "WARN", "FAIL") else ""
        item_id = self.tree.insert("", tk.END, values=values, tags=(tag,))
        self.tree.see(item_id)
        self.refresh_statistics()

    def refresh_statistics(self):
        st = self.data_manager.get_ri_statistics()
        if not st:
            self.stats_var.set("暂无有效内阻数据")
            return
        self.stats_var.set(
            f"有效样本 N={st['count']}  |  "
            f"均值 μ={st['mean']:.4f} Ω  |  "
            f"中位数={st['median']:.4f} Ω  |  "
            f"标准差 σ={st['std']:.4f} Ω  |  "
            f"Min={st['min']:.4f} Ω  |  Max={st['max']:.4f} Ω  |  "
            f"μ±2σ=[{st['mu_minus_2sigma']:.4f}, {st['mu_plus_2sigma']:.4f}]  |  "
            f"μ±3σ=[{st['mu_minus_3sigma']:.4f}, {st['mu_plus_3sigma']:.4f}]"
        )

    def delete_selected(self):
        selection = self.tree.selection()
        if not selection:
            messagebox.showinfo("提示", "请先选中要删除的记录行")
            return
        item_id = selection[0]
        idx = self.tree.index(item_id)
        ok, msg = self.data_manager.remove_record(idx)
        if ok:
            self.tree.delete(item_id)
            self.refresh_statistics()
            logging.info(msg)
        else:
            messagebox.showerror("错误", msg)

    def confirm_clear_data(self):
        if not self.data_manager.records:
            messagebox.showinfo("提示", "表格中没有数据可清除")
            return
        if messagebox.askyesno(
            "确认清除",
            "确定要清除所有测试数据吗？此操作不可撤销。",
            icon=messagebox.WARNING,
        ):
            self.clear_data()

    def clear_data(self):
        success, msg = self.data_manager.clear_data()
        if success:
            for item in self.tree.get_children():
                self.tree.delete(item)
            self.refresh_statistics()
            logging.info(msg)
