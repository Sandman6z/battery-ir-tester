import logging
import os
import subprocess
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from ..config import Config
from ..measurement import InternalResistanceTester, compute_multi_load_summary
from .components.connection_panel import ConnectionPanel
from .components.control_panel import ControlPanel
from .components.data_panel import DataPanel


class MainWindow:
    def __init__(self, root, device_controller, data_manager):
        self.root = root
        self.device_controller = device_controller
        self.data_manager = data_manager
        self.connection_manager = device_controller.connection_manager
        self.tester = InternalResistanceTester(device_controller)

        self.root.title(Config.WINDOW_TITLE)
        self.root.geometry(Config.WINDOW_GEOMETRY)

        self.is_testing = False
        self._stop_event = threading.Event()

        self.create_widgets()
        self.setup_menu()

        # 启动扫描
        threading.Thread(target=self.scan_devices, daemon=True).start()

    def create_widgets(self):
        main_frame = ttk.Frame(self.root, padding="10")
        main_frame.pack(fill=tk.BOTH, expand=True)

        # 1. 连接面板
        self.connection_panel = ConnectionPanel(
            main_frame,
            self.device_controller,
            on_connect_status_change=self.on_device_status_change,
            on_rescan=self.on_rescan_clicked,
        )
        self.connection_panel.pack(fill=tk.X, pady=5)

        # 2. 锂电池内阻测试参数与控制面板
        self.control_panel = ControlPanel(main_frame, self.device_controller)
        self.control_panel.set_callbacks(
            on_start_test=self.start_ir_test,
            on_stop_test=self.stop_ir_test,
            on_measure_ocv=self.measure_ocv,
            on_force_off=self.force_load_off,
        )
        self.control_panel.pack(fill=tk.X, pady=5)

        # 3. 测试结果表格与 SOP 统计面板
        self.data_panel = DataPanel(
            main_frame,
            self.data_manager,
            on_export_csv=self.save_to_csv,
        )
        self.data_panel.pack(fill=tk.BOTH, expand=True, pady=5)

    def setup_menu(self):
        menubar = tk.Menu(self.root)
        file_menu = tk.Menu(menubar, tearoff=0)
        file_menu.add_command(label="导出测试数据到 CSV...", command=self.save_to_csv)
        file_menu.add_separator()
        file_menu.add_command(label="退出", command=self.on_closing)
        menubar.add_cascade(label="文件", menu=file_menu)
        self.root.config(menu=menubar)
        self.root.protocol("WM_DELETE_WINDOW", self.on_closing)

    # ── 设备扫描与连接（复用现有架构） ──

    def scan_devices(self):
        """新流程：扫描 → 自动连接（单一决策点，无双重触发）"""
        self.root.after(0, lambda: self.connection_panel.status_label.config(
            text="正在扫描设备...", foreground="orange"
        ))

        def on_device_found(display_text, resource, device_key):
            self.root.after(0, lambda: _update_list(display_text, resource, device_key))

        def _update_list(display_text, resource, device_key):
            if display_text not in current_list:
                current_list.append(display_text)
                current_info[display_text] = resource
                self.connection_panel.update_device_list(
                    current_list, current_info, None, None, None
                )

        current_list = []
        current_info = {}

        try:
            scan_result = self.device_controller.scan_devices(
                on_device_found=on_device_found
            )
            device_list, device_info, it8811, dmm, keysight = scan_result

            def phase2_connect():
                self.connection_panel.update_device_list(
                    device_list, device_info, it8811, dmm, keysight
                )

                if not any([it8811, dmm, keysight]):
                    self.connection_panel.on_scan_complete(False, "未找到设备")
                    logging.warning("扫描完成，未找到任何已知设备")
                    return

                self.connection_panel.status_label.config(
                    text="正在连接设备...", foreground="orange"
                )

                def on_connect(device_key, success, msg):
                    self.root.after(0, lambda: self._update_device_status(
                        device_key, success, msg
                    ))

                def do_auto_connect():
                    self.connection_manager.auto_connect(
                        scan_result, self.device_controller, on_connect=on_connect
                    )

                    connected_count = sum([
                        self.device_controller.it8811_connected,
                        self.device_controller.dmm6500_connected,
                        self.device_controller.keysight_34461a_connected,
                    ])
                    total = sum([1 for d in [it8811, dmm, keysight] if d])

                    def report_status():
                        if connected_count == total:
                            msg = f"所有设备已连接 ({connected_count}/{total})"
                            self.connection_panel.on_scan_complete(True, msg)
                        elif connected_count > 0:
                            msg = f"部分设备已连接 ({connected_count}/{total})"
                            self.connection_panel.on_scan_complete(True, msg)
                        else:
                            msg = "设备连接失败，请检查后重新扫描"
                            self.connection_panel.on_scan_complete(False, msg)

                    self.root.after(0, report_status)

                threading.Thread(target=do_auto_connect, daemon=True).start()

            self.root.after(0, phase2_connect)

        except Exception as e:
            logging.error(f"扫描失败: {e}")
            self.root.after(0, lambda: self.connection_panel.on_scan_complete(
                False, f"扫描失败: {str(e)}"
            ))

    def on_rescan_clicked(self):
        if self.is_testing:
            messagebox.showwarning("提示", "测试进行中，请先停止测试再重新扫描")
            return
        threading.Thread(target=self.rescan_devices, daemon=True).start()

    def rescan_devices(self):
        def on_device_found(display_text, resource, device_key):
            self.root.after(0, lambda: _update_list(display_text, resource, device_key))

        def _update_list(display_text, resource, device_key):
            if display_text not in current_list:
                current_list.append(display_text)
                current_info[display_text] = resource
                self.connection_panel.update_device_list(
                    current_list, current_info, None, None, None
                )

        current_list = []
        current_info = {}

        if self.device_controller.it8811_connected:
            self.device_controller.set_load_input(False, fast=True)
            self.device_controller.disconnect_it8811()
        if self.device_controller.dmm6500_connected:
            self.device_controller.disconnect_dmm6500()
        if self.device_controller.keysight_34461a_connected:
            self.device_controller.disconnect_keysight_34461a()

        try:
            scan_result = self.device_controller.scan_devices(
                on_device_found=on_device_found
            )

            def reconnect():
                self.connection_panel.update_device_list(
                    scan_result[0], scan_result[1],
                    scan_result[2], scan_result[3], scan_result[4]
                )

                if not any([scan_result[2], scan_result[3], scan_result[4]]):
                    self.connection_panel.on_scan_complete(False, "未找到设备")
                    return

                self.connection_panel.status_label.config(
                    text="正在连接设备...", foreground="orange"
                )

                def on_connect(device_key, success, msg):
                    self.root.after(0, lambda: self._update_device_status(
                        device_key, success, msg
                    ))

                def do_reconnect():
                    self.connection_manager.auto_connect(
                        scan_result, self.device_controller, on_connect=on_connect
                    )

                    connected = sum([
                        self.device_controller.it8811_connected,
                        self.device_controller.dmm6500_connected,
                        self.device_controller.keysight_34461a_connected,
                    ])
                    total = sum([1 for d in [
                        scan_result[2], scan_result[3], scan_result[4]
                    ] if d])

                    def report_status():
                        if connected == total:
                            self.connection_panel.on_scan_complete(True, f"所有设备已连接 ({connected}/{total})")
                        elif connected > 0:
                            self.connection_panel.on_scan_complete(True, f"部分设备已连接 ({connected}/{total})")
                        else:
                            self.connection_panel.on_scan_complete(False, "设备连接失败")

                    self.root.after(0, report_status)

                threading.Thread(target=do_reconnect, daemon=True).start()

            self.root.after(0, reconnect)

        except Exception as e:
            logging.error(f"重新扫描失败: {e}")
            self.root.after(0, lambda: self.connection_panel.on_scan_complete(
                False, f"重新扫描失败: {str(e)}"
            ))

    def _sync_control_buttons(self):
        self.control_panel.update_button_states(
            it8811_connected=self.device_controller.it8811_connected,
            dmm6500_connected=self.device_controller.dmm6500_connected,
            keysight_connected=self.device_controller.keysight_34461a_connected,
        )

    def on_device_status_change(self, device_type, connected):
        self._sync_control_buttons()

    def _update_device_status(self, device_key, success, msg):
        status_map = {
            'it8811': ('it8811_status', 'it8811_button'),
            'dmm6500': ('dmm6500_status', 'dmm6500_button'),
            'keysight_34461a': ('keysight_status', 'keysight_button'),
        }
        mapper = {
            'it8811': 'it8811',
            'dmm6500': 'dmm6500',
            'keysight_34461a': 'keysight',
        }

        config = status_map.get(device_key)
        if not config:
            return

        status_attr, button_attr = config
        panel = self.connection_panel
        status_label = getattr(panel, status_attr)
        button = getattr(panel, button_attr)

        if success:
            status_label.config(text="已连接", foreground="green")
            button.config(text="断开")
        else:
            status_label.config(text="错误", foreground="red")
            panel._set_tooltip(status_label, msg)

        panel._set_connecting(mapper.get(device_key, device_key), False)
        button.config(state=tk.NORMAL)
        self.on_device_status_change(device_key, success)

    # ── 锂电池内阻测试流程 ──

    def start_ir_test(self):
        if self.is_testing:
            return

        try:
            sample_id, test_config = self.control_panel.build_test_config()
        except ValueError as e:
            messagebox.showerror("参数错误", str(e))
            return

        self.is_testing = True
        self._stop_event.clear()
        self.control_panel.set_testing_state(True)
        self.control_panel.set_status(f"开始测试 {sample_id}...", "#E65100")

        def on_progress(msg: str):
            self.root.after(0, lambda m=msg: self.control_panel.set_status(m, "#E65100"))

        def on_step_result(record):
            def _update_ui():
                self.data_manager.add_record(record)
                self.data_panel.add_record_row(record)
            self.root.after(0, _update_ui)

        def task():
            try:
                ok, records, msg = self.tester.run_test(
                    sample_id=sample_id,
                    config=test_config,
                    on_progress=on_progress,
                    on_step_result=on_step_result,
                    should_stop=self._stop_event.is_set,
                )

                def _finish():
                    if ok and records:
                        summary = compute_multi_load_summary(records)
                        if summary:
                            text = (
                                f"完成 {sample_id} ({summary['count']}档): "
                                f"平均 Ri = {summary['mean_ri_ohm']:.4f} Ω, "
                                f"极差 ΔRi = {summary['spread_ri_ohm']:.4f} Ω"
                            )
                        else:
                            r = records[-1]
                            ri_s = f"{r.r_internal_ohm:.4f} Ω" if r.r_internal_ohm is not None else "N/A"
                            text = (
                                f"完成 {sample_id}: Ri = {ri_s} "
                                f"(V_idle={r.v_idle:.4f}V, V_load={r.v_load:.4f}V, "
                                f"I={r.i_load_ma:.3f}mA, 通电={r.load_duration_s:.2f}s) [{r.status}]"
                            )
                        color = "#1B5E20" if all(r.status == "PASS" for r in records) else "#E65100"
                        self.control_panel.set_status(text, color)
                        self.control_panel.increment_sample_id()
                    else:
                        self.control_panel.set_status(f"测试未完成: {msg}", "#C62828")
                        if not self._stop_event.is_set():
                            messagebox.showerror("测试失败", msg)

                self.root.after(0, _finish)
            except Exception as e:
                logging.exception("内阻测试异常")
                self.root.after(0, lambda err=str(e): (
                    self.control_panel.set_status(f"测试异常: {err}", "#C62828"),
                    messagebox.showerror("测试异常", err),
                ))
            finally:
                def _cleanup():
                    self.is_testing = False
                    self._stop_event.clear()
                    self.control_panel.set_testing_state(False)
                    self._sync_control_buttons()
                self.root.after(0, _cleanup)

        threading.Thread(target=task, daemon=True).start()

    def stop_ir_test(self):
        """请求立即停止测试并断开负载"""
        self._stop_event.set()
        self.control_panel.set_status("正在停止并断开负载...", "#C62828")
        logging.info("用户请求紧急停止内阻测试")

    def measure_ocv(self):
        """SOP 6.2.2 单次开路电压快速测量"""
        if self.is_testing:
            return
        self.control_panel.ocv_btn.config(state=tk.DISABLED)
        self.control_panel.set_status("正在测量开路电压 (OCV)...", "#E65100")

        def task():
            ok, v_oc, dur, msg = self.tester.measure_ocv()
            def _done():
                color = "#1B5E20" if ok else "#C62828"
                self.control_panel.set_status(f"开路电压: {msg}" if ok else msg, color)
                if not ok:
                    messagebox.showerror("OCV 测量失败", msg)
                self._sync_control_buttons()
            self.root.after(0, _done)

        threading.Thread(target=task, daemon=True).start()

    def force_load_off(self):
        """安全操作：立即发送 INP 0 断开电子负载"""
        self._stop_event.set()

        def task():
            ok, msg = self.device_controller.set_load_input(False, fast=True)
            def _done():
                if ok:
                    self.control_panel.set_status("已强制断开电子负载 (INP OFF)", "#1B5E20")
                else:
                    self.control_panel.set_status(f"断开负载失败: {msg}", "#C62828")
                    messagebox.showerror("错误", msg)
            self.root.after(0, _done)

        threading.Thread(target=task, daemon=True).start()

    def save_to_csv(self):
        if not self.data_manager.records:
            messagebox.showinfo("提示", "没有数据可导出")
            return

        filepath = filedialog.asksaveasfilename(
            title="导出电池内阻测试数据",
            defaultextension=".csv",
            filetypes=[("CSV 文件", "*.csv"), ("所有文件", "*.*")],
        )
        if not filepath:
            return

        success, msg, filename = self.data_manager.save_to_csv(filepath)
        if success:
            if messagebox.askyesno("保存成功", f"{msg}\n是否立即打开文件？"):
                try:
                    if os.name == 'nt':
                        os.startfile(filename)
                    else:
                        subprocess.call(['open', filename])
                except Exception as e:
                    messagebox.showerror("错误", str(e))
        else:
            messagebox.showerror("错误", msg)

    def on_closing(self):
        self._stop_event.set()
        try:
            if self.device_controller.it8811_connected:
                self.device_controller.set_load_input(False, fast=True)
            self.device_controller.disconnect_it8811()
            self.device_controller.disconnect_dmm6500()
            self.device_controller.disconnect_keysight_34461a()
        except Exception:
            pass

        if self.data_manager.records:
            if messagebox.askyesno("退出", "当前有未保存的测试数据，是否导出 CSV？"):
                self.save_to_csv()
        self.root.destroy()
