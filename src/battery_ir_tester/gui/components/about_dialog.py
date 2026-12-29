"""帮助与关于弹窗：附 QAA SOP v2.3 第 6.2.4 节原文、Figure 8 电路图与软件信息。"""
import os
import platform
import subprocess
import sys
import tkinter as tk
from tkinter import ttk
import webbrowser

from ... import __version__

REPO_URL = "https://github.com/Sandman6z/battery-ir-tester"

SOP_624_TITLE = "6.2.4 Internal Resistance"
SOP_624_SOURCE = (
    "Source: Quality Assurance Agreement / Battery Quality Requirements "
    "(BatteryQualityRequirements_v2.3.pdf, Pages 19–20)"
)
SOP_624_PART1 = """The Internal Resistance is calculated by applying different loads to the battery and measuring the load current and the resulting battery voltage. The resistance can then be calculated from the difference of the resulting voltages divided by the difference of the load currents.

The Idle Voltage can be used as one load of 0mA. As a second load, a current smaller than the specified maximum current of the battery should be used.

Ideally, this measurement is performed automatically, with a delay of 1 second between applying the DC load and measuring the load values. After measuring, the load must be disconnected immediately, not later than 2 seconds after applying the load.

A voltmeter is applied directly to the battery terminals. Additionally, a resistive load is applied to the battery terminals, in series with an ampere meter to measure the load current. The used voltmeter should have an accuracy of at least 1mV, the ampere meter should have an accuracy of 1µA or better."""

SOP_624_PART2 = """Record the exact current with the ampere meter, and the resulting battery voltage with the voltmeter. With these measured values, and the idle voltage measured in the previous step, the battery internal resistance can be calculated as:

        Ri = (V_idle - V_load) / I_load

For example, if the Idle voltage is 3.423V, and the load voltage is 3.42V at a load current of 0.47mA, the internal resistance would be calculated as:

        Ri = (3.423V - 3.42V) / 0.47mA = 6.38Ω

To increase the accuracy, additional measurements can be made. For each measurement, the difference of the voltages divided by the difference of the currents results in the internal resistance. All resistance values calculated for one battery should be approximately the same (the lower the difference, the lower the measurement error)."""


def _get_pyvisa_version() -> str:
    try:
        import pyvisa
        return getattr(pyvisa, "__version__", "unknown")
    except Exception:
        return "未安装"


def _draw_figure8(canvas: tk.Canvas):
    """在 Canvas 上绘制 SOP v2.3 Figure 8 等效测量电路图。"""
    c = canvas
    c.delete("all")
    cx = 290

    # Battery Pack 虚线框
    c.create_rectangle(cx - 195, 22, cx - 55, 118, outline="#334155", width=1.5, dash=(4, 3))
    c.create_text(cx - 125, 12, text="Battery Pack", font=("Microsoft YaHei UI", 8, "bold"), fill="#1E293B")

    # 电芯符号 (+ 长线 / - 短粗线)
    c.create_line(cx - 172, 42, cx - 172, 62, fill="#0F172A", width=2)
    c.create_line(cx - 188, 62, cx - 156, 62, fill="#0F172A", width=2)
    c.create_line(cx - 180, 70, cx - 164, 70, fill="#0F172A", width=3.5)
    c.create_line(cx - 172, 70, cx - 172, 102, fill="#0F172A", width=2)
    c.create_text(cx - 160, 50, text="+", font=("Consolas", 10, "bold"), fill="#DC2626")

    # 内阻 Ri
    c.create_line(cx - 172, 42, cx - 135, 42, fill="#0F172A", width=2)
    c.create_rectangle(cx - 135, 34, cx - 95, 50, fill="#FFFFFF", outline="#0F172A", width=2)
    c.create_text(cx - 115, 25, text="Ri", font=("Consolas", 9, "bold"), fill="#0F172A")

    # 上下母线
    c.create_line(cx - 95, 42, cx + 65, 42, fill="#0F172A", width=2)
    c.create_line(cx - 172, 102, cx + 150, 102, fill="#0F172A", width=2)

    # 端子圆点
    for tx, ty in [(cx - 55, 42), (cx - 55, 102)]:
        c.create_oval(tx - 3.5, ty - 3.5, tx + 3.5, ty + 3.5, fill="#FFFFFF", outline="#0F172A", width=1.8)

    # 电压表 V (并联)
    c.create_line(cx + 2, 42, cx + 2, 54, fill="#0D9488", width=2)
    c.create_line(cx + 2, 90, cx + 2, 102, fill="#0D9488", width=2)
    c.create_oval(cx - 16, 54, cx + 20, 90, fill="#F0FDFA", outline="#0D9488", width=2)
    c.create_text(cx + 2, 72, text="V", font=("Consolas", 13, "bold"), fill="#0F766E")
    c.create_text(cx - 32, 72, text="V_load", font=("Consolas", 8, "bold"), fill="#0F766E")

    # 电流表 A (串联)
    c.create_line(cx + 65, 42, cx + 65, 42, fill="#0F172A", width=2)
    c.create_oval(cx + 65, 24, cx + 101, 60, fill="#FFF1F2", outline="#BE123C", width=2)
    c.create_text(cx + 83, 42, text="A", font=("Consolas", 13, "bold"), fill="#9F1239")
    c.create_text(cx + 50, 22, text="I_load", font=("Consolas", 8, "bold"), fill="#9F1239")
    c.create_polygon(cx + 54, 42, cx + 46, 38, cx + 46, 46, fill="#9F1239", outline="")

    # 负载 R_load
    c.create_line(cx + 101, 42, cx + 150, 42, fill="#0F172A", width=2)
    c.create_line(cx + 150, 42, cx + 150, 52, fill="#0F172A", width=2)
    c.create_rectangle(cx + 141, 52, cx + 159, 92, fill="#FFFFFF", outline="#0F172A", width=2)
    c.create_line(cx + 150, 92, cx + 150, 102, fill="#0F172A", width=2)
    c.create_text(cx + 185, 72, text="R_load", font=("Consolas", 9, "bold"), fill="#0F172A")

    # 图注
    c.create_text(
        cx, 134,
        text="Figure 8: Circuit used for internal resistance measurement",
        font=("Microsoft YaHei UI", 8), fill="#2563EB",
    )


class HelpAboutDialog(tk.Toplevel):
    """「帮助 / 关于」双标签对话框：SOP 6.2.4 原文 + 关于本软件。"""

    def __init__(self, parent, initial_tab: str = "sop"):
        super().__init__(parent)
        self.title("帮助与关于 — Battery IR Tester")
        self.geometry("680x560")
        self.minsize(640, 480)
        self.transient(parent)

        container = ttk.Frame(self, padding="10")
        container.pack(fill=tk.BOTH, expand=True)

        self.notebook = ttk.Notebook(container)
        self.notebook.pack(fill=tk.BOTH, expand=True)

        self.sop_tab = ttk.Frame(self.notebook, padding="8")
        self.about_tab = ttk.Frame(self.notebook, padding="14")
        self.notebook.add(self.sop_tab, text="  SOP 6.2.4 原文  ")
        self.notebook.add(self.about_tab, text="  关于本软件  ")

        self._build_sop_tab()
        self._build_about_tab()

        if initial_tab == "about":
            self.notebook.select(self.about_tab)
        else:
            self.notebook.select(self.sop_tab)

        btn_bar = ttk.Frame(container, padding=(0, 8, 0, 0))
        btn_bar.pack(fill=tk.X)
        ttk.Button(btn_bar, text="关闭", command=self.destroy).pack(side=tk.RIGHT)

    def _build_sop_tab(self):
        # 标题与来源
        tk.Label(
            self.sop_tab, text=SOP_624_TITLE,
            font=("Microsoft YaHei UI", 12, "bold"), anchor="w", foreground="#0F172A",
        ).pack(fill=tk.X)
        tk.Label(
            self.sop_tab, text=SOP_624_SOURCE,
            font=("Microsoft YaHei UI", 8), anchor="w", foreground="#64748B",
        ).pack(fill=tk.X, pady=(0, 6))

        # 可滚动原文区（含 Figure 8 Canvas）
        wrapper = ttk.Frame(self.sop_tab)
        wrapper.pack(fill=tk.BOTH, expand=True)

        text = tk.Text(
            wrapper, wrap=tk.WORD, font=("Segoe UI", 9),
            background="#FFFFFF", relief=tk.SOLID, borderwidth=1,
            padx=12, pady=10, spacing2=2, spacing3=4,
        )
        scroll = ttk.Scrollbar(wrapper, orient=tk.VERTICAL, command=text.yview)
        text.configure(yscrollcommand=scroll.set)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)
        text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        text.tag_config("formula", font=("Consolas", 10, "bold"), foreground="#0F172A")
        text.insert(tk.END, SOP_624_PART1 + "\n\n")

        fig_canvas = tk.Canvas(
            text, width=580, height=148, background="#FAFBFD",
            highlightthickness=1, highlightbackground="#CBD5E1",
        )
        _draw_figure8(fig_canvas)
        text.window_create(tk.END, window=fig_canvas, padx=4, pady=6)
        text.insert(tk.END, "\n\n")

        for line in SOP_624_PART2.splitlines():
            if line.strip().startswith("Ri ="):
                text.insert(tk.END, line + "\n", "formula")
            else:
                text.insert(tk.END, line + "\n")

        text.configure(state=tk.DISABLED)

    def _build_about_tab(self):
        tk.Label(
            self.about_tab,
            text="Battery IR Tester",
            font=("Microsoft YaHei UI", 16, "bold"), foreground="#0F172A", anchor="w",
        ).pack(fill=tk.X)
        tk.Label(
            self.about_tab,
            text="锂电池直流内阻自动化测试工具（严格遵循 QAA SOP v2.3 第 6.2.4 节）",
            font=("Microsoft YaHei UI", 9), foreground="#475569", anchor="w",
        ).pack(fill=tk.X, pady=(2, 12))

        info_rows = [
            ("软件版本", f"v{__version__}"),
            ("测试依据", "VusionGroup QAA SOP v2.3 — Section 6.2.4 (Internal Resistance / Figure 8)"),
            ("默认模式", "CR（恒阻 Ω），支持切换 CC（恒流 mA）"),
            ("安全机制", "异常 / 急停 / 关闭 / 重扫必执行 INP 0；通电超时 > 2.0 s 标 WARN"),
            ("支持仪器", "ITECH IT8811 · Keithley DMM6500 · Keysight 34461A"),
            ("运行环境", f"Python {sys.version.split()[0]} · PyVISA {_get_pyvisa_version()} · {platform.system()} {platform.release()}"),
            ("开源许可", "GNU General Public License v3.0 (GPL-3.0)"),
        ]
        grid = ttk.Frame(self.about_tab)
        grid.pack(fill=tk.X, pady=(0, 14))
        for r, (label, val) in enumerate(info_rows):
            tk.Label(
                grid, text=f"{label}：", width=11, anchor="nw",
                font=("Microsoft YaHei UI", 9, "bold"), foreground="#334155",
            ).grid(row=r, column=0, sticky="nw", pady=4)
            tk.Label(
                grid, text=val, anchor="w", justify=tk.LEFT, wraplength=480,
                font=("Microsoft YaHei UI", 9), foreground="#0F172A",
            ).grid(row=r, column=1, sticky="w", pady=4)

        ttk.Separator(self.about_tab, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=8)

        link_row = ttk.Frame(self.about_tab)
        link_row.pack(fill=tk.X, pady=6)
        tk.Label(
            link_row, text="GitHub 仓库：",
            font=("Microsoft YaHei UI", 9, "bold"), foreground="#334155",
        ).pack(side=tk.LEFT)
        repo_link = tk.Label(
            link_row, text=REPO_URL,
            font=("Microsoft YaHei UI", 9, "underline"),
            foreground="#2563EB", cursor="hand2",
        )
        repo_link.pack(side=tk.LEFT, padx=(4, 0))
        repo_link.bind("<Button-1>", lambda e: webbrowser.open(REPO_URL))

        btn_row = ttk.Frame(self.about_tab)
        btn_row.pack(fill=tk.X, pady=(10, 0))
        ttk.Button(btn_row, text="打开日志目录 (logs/)", command=self._open_logs_dir).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(btn_row, text="查看 SOP 6.2.4 原文", command=lambda: self.notebook.select(self.sop_tab)).pack(side=tk.LEFT)

    @staticmethod
    def _open_logs_dir():
        log_dir = os.path.abspath("logs")
        os.makedirs(log_dir, exist_ok=True)
        if sys.platform.startswith("win"):
            os.startfile(log_dir)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", log_dir])
        else:
            subprocess.Popen(["xdg-open", log_dir])
