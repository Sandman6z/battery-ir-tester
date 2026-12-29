import logging
import tkinter as tk
from ..theme import COLORS, FONT_MONO, FONT_UI_BOLD
from tkinter import messagebox, ttk
from typing import Callable, Optional

from ...measurement.internal_resistance import MeasurementRecord


class DataPanel(ttk.LabelFrame):
    """锂电池内阻测试结果表格与 SOP 第 6 章实时统计面板"""

    COLUMNS = (
        ("sample_id", "样品编号", 95),
        ("load_setting", "负载设定", 85),
        ("v_idle", "V_idle (V)", 90),
        ("v_load", "V_load (V)", 90),
        ("i_load", "I_load (mA)", 95),
        ("delta_v", "ΔV (mV)", 85),
        ("ri_ohm", "内阻 Ri (Ω)", 100),
        ("duration", "通电 (s)", 75),
        ("status", "状态", 65),
        ("note", "备注", 160),
        ("timestamp", "测试时间", 135),
    )

    def __init__(self, master, data_manager, on_export_csv: Optional[Callable[[], None]] = None):
        super().__init__(master, text="测试记录与 SOP 统计汇总", padding="10")
        self.data_manager = data_manager
        self._on_export_csv = on_export_csv

        self.create_widgets()
        self.refresh_statistics()

    def create_widgets(self):
        self._setup_styles()

        # ── 底部操作栏（先 pack 到 BOTTOM，确保任何窗口尺寸下都不会被表格挤掉） ──
        btn_frame = ttk.Frame(self)
        btn_frame.pack(side=tk.BOTTOM, fill=tk.X, pady=(4, 0))

        self.export_btn = ttk.Button(
            btn_frame, text="导出 CSV (含统计)", command=self._handle_export
        )
        self.export_btn.pack(side=tk.LEFT, padx=(0, 8))

        self.delete_btn = ttk.Button(
            btn_frame, text="删除选中行", command=self.delete_selected
        )
        self.delete_btn.pack(side=tk.RIGHT, padx=(8, 0))

        self.clear_data_button = ttk.Button(
            btn_frame, text="清除全部数据", command=self.confirm_clear_data
        )
        self.clear_data_button.pack(side=tk.RIGHT)

        # ── SOP 第 6 章统计摘要栏（紧贴底部操作栏上方） ──
        stats_frame = ttk.LabelFrame(self, text="SOP 第 6 章统计汇总 — 内阻 Ri (Ω)", padding="6")
        stats_frame.pack(side=tk.BOTTOM, fill=tk.X, pady=(6, 4))

        self.stats_var = tk.StringVar(value="暂无有效内阻数据")
        ttk.Label(stats_frame, textvariable=self.stats_var, font=("TkDefaultFont", 9)).pack(
            side=tk.LEFT, fill=tk.X, expand=True
        )

        # ── 表格容器（最后 pack，自动占满剩余空间） ──
        table_container = ttk.Frame(self)
        table_container.pack(fill=tk.BOTH, expand=True)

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

        self.tree.tag_configure("PASS", foreground=COLORS["success"], background="#F0FDF4")
        self.tree.tag_configure("WARN", foreground=COLORS["warn"], background="#FFFBEB")
        self.tree.tag_configure("FAIL", foreground=COLORS["danger"], background="#FEF2F2")

        vscroll = ttk.Scrollbar(table_container, orient=tk.VERTICAL, command=self.tree.yview)
        hscroll = ttk.Scrollbar(table_container, orient=tk.HORIZONTAL, command=self.tree.xview)
        self.tree.configure(yscrollcommand=vscroll.set, xscrollcommand=hscroll.set)

        self.tree.grid(row=0, column=0, sticky="nsew")
        vscroll.grid(row=0, column=1, sticky="ns")
        hscroll.grid(row=1, column=0, sticky="ew")
        table_container.rowconfigure(0, weight=1)
        table_container.columnconfigure(0, weight=1)

    def _setup_styles(self):
        style = ttk.Style()
        style.configure(
            "DataPanel.Treeview",
            background=COLORS["surface"],
            foreground=COLORS["text"],
            fieldbackground=COLORS["surface"],
            bordercolor=COLORS["border"],
            rowheight=26,
            font=FONT_MONO,
        )
        style.configure(
            "DataPanel.Treeview.Heading",
            background=COLORS["surface_alt"],
            foreground="#334155",
            bordercolor=COLORS["border"],
            font=FONT_UI_BOLD,
            padding=(6, 5),
        )
        style.map("DataPanel.Treeview", background=[("selected", COLORS["primary_soft"])], foreground=[("selected", COLORS["text"])])

    def _handle_export(self):
        if self._on_export_csv:
            self._on_export_csv()

    def add_record_row(self, record: MeasurementRecord):
        """在表格末尾添加一条测试记录并刷新统计栏"""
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
        """重新计算并显示 SOP 第 6 章统计指标"""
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
        else:
            messagebox.showerror("错误", msg)
