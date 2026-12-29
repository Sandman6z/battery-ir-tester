import csv
import math
import statistics
from datetime import datetime
from typing import Dict, List, Optional, Tuple

from ..measurement.internal_resistance import MeasurementRecord


def compute_sop_stats(values: List[float]) -> Optional[Dict[str, float]]:
    """
    按照 SOP 第 6 章要求计算统计指标：
    均值 μ、中位数 Median、标准差 σ、μ±2σ、μ±3σ、最小值 Min、最大值 Max。
    """
    clean = [v for v in values if v is not None and math.isfinite(v)]
    n = len(clean)
    if n == 0:
        return None

    mean_val = statistics.mean(clean)
    median_val = statistics.median(clean)
    std_val = statistics.stdev(clean) if n >= 2 else 0.0
    min_val = min(clean)
    max_val = max(clean)

    return {
        "count": n,
        "mean": mean_val,
        "median": median_val,
        "std": std_val,
        "min": min_val,
        "max": max_val,
        "mu_minus_2sigma": mean_val - 2.0 * std_val,
        "mu_plus_2sigma": mean_val + 2.0 * std_val,
        "mu_minus_3sigma": mean_val - 3.0 * std_val,
        "mu_plus_3sigma": mean_val + 3.0 * std_val,
    }


class DataManager:
    """锂电池内阻测试数据管理器（支持 SOP 第 6 章统计与 CSV 导出）"""

    def __init__(self):
        self.records: List[MeasurementRecord] = []

    @property
    def data(self) -> List[MeasurementRecord]:
        """兼容旧代码检查 if data_manager.data"""
        return self.records

    def add_record(self, record: MeasurementRecord) -> Tuple[bool, int]:
        """添加一条测量记录，返回 (True, 当前总记录数)"""
        self.records.append(record)
        return True, len(self.records)

    def remove_record(self, index: int) -> Tuple[bool, str]:
        """按索引删除单条记录"""
        if 0 <= index < len(self.records):
            removed = self.records.pop(index)
            return True, f"已删除记录: {removed.sample_id} ({removed.load_setting})"
        return False, "无效的记录索引"

    def get_ri_statistics(self) -> Optional[Dict[str, float]]:
        """获取所有有效内阻 Ri (Ω) 的 SOP 统计值"""
        ris = [r.r_internal_ohm for r in self.records if r.r_internal_ohm is not None]
        return compute_sop_stats(ris)

    def get_all_statistics(self) -> Dict[str, Optional[Dict[str, float]]]:
        """获取 V_idle、V_load、I_load、Ri 各项统计指标"""
        return {
            "v_idle": compute_sop_stats([r.v_idle for r in self.records]),
            "v_load": compute_sop_stats([r.v_load for r in self.records]),
            "i_load_ma": compute_sop_stats([r.i_load_ma for r in self.records]),
            "r_internal_ohm": self.get_ri_statistics(),
        }

    def save_to_csv(self, filepath: Optional[str] = None) -> Tuple[bool, str, str]:
        """保存详细测试记录与 SOP 第 6 章统计汇总到 CSV 文件（UTF-8 BOM，兼容 Excel）"""
        if not self.records:
            return False, "没有数据可保存", ""

        try:
            filename = filepath or f"battery_ir_test_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"

            with open(filename, "w", newline="", encoding="utf-8-sig") as csvfile:
                writer = csv.writer(csvfile)

                # 第一部分：单次测试明细
                writer.writerow([
                    "样品编号",
                    "档位序号",
                    "测试时间",
                    "负载模式",
                    "负载设定",
                    "空载电压 V_idle (V)",
                    "负载电压 V_load (V)",
                    "负载电流 I_load (mA)",
                    "压降 ΔV (mV)",
                    "内阻 Ri (Ω)",
                    "内阻 Ri (mΩ)",
                    "通电时长 (s)",
                    "判定状态",
                    "备注",
                ])

                for r in self.records:
                    ri_ohm_str = f"{r.r_internal_ohm:.6f}" if r.r_internal_ohm is not None else ""
                    ri_mohm_str = f"{r.r_internal_mohm:.3f}" if r.r_internal_mohm is not None else ""
                    writer.writerow([
                        r.sample_id,
                        r.step_index,
                        r.timestamp,
                        r.load_mode,
                        r.load_setting,
                        f"{r.v_idle:.6f}",
                        f"{r.v_load:.6f}",
                        f"{r.i_load_ma:.4f}",
                        f"{r.delta_v_mv:.3f}",
                        ri_ohm_str,
                        ri_mohm_str,
                        f"{r.load_duration_s:.3f}",
                        r.status,
                        r.note,
                    ])

                # 第二部分：SOP 第 6 章统计汇总
                all_stats = self.get_all_statistics()
                writer.writerow([])
                writer.writerow(["=== SOP 统计汇总 (Section 6) ==="])
                writer.writerow([
                    "参数",
                    "有效样本数 N",
                    "均值 μ",
                    "中位数 Median",
                    "标准差 σ",
                    "最小值 Min",
                    "最大值 Max",
                    "μ - 2σ",
                    "μ + 2σ",
                    "μ - 3σ",
                    "μ + 3σ",
                ])

                label_map = [
                    ("r_internal_ohm", "内阻 Ri (Ω)", 6),
                    ("v_idle", "空载电压 V_idle (V)", 6),
                    ("v_load", "负载电压 V_load (V)", 6),
                    ("i_load_ma", "负载电流 I_load (mA)", 4),
                ]
                for key, label, digits in label_map:
                    st = all_stats.get(key)
                    if st:
                        fmt = f"{{:.{digits}f}}"
                        writer.writerow([
                            label,
                            st["count"],
                            fmt.format(st["mean"]),
                            fmt.format(st["median"]),
                            fmt.format(st["std"]),
                            fmt.format(st["min"]),
                            fmt.format(st["max"]),
                            fmt.format(st["mu_minus_2sigma"]),
                            fmt.format(st["mu_plus_2sigma"]),
                            fmt.format(st["mu_minus_3sigma"]),
                            fmt.format(st["mu_plus_3sigma"]),
                        ])

            return True, f"数据已保存到 {filename}", filename
        except Exception as e:
            return False, f"保存数据失败: {str(e)}", ""

    def clear_data(self) -> Tuple[bool, str]:
        """清空所有测试记录"""
        self.records = []
        return True, "数据已清空"
