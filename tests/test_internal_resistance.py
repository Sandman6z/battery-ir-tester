import csv
import os
import tempfile
import unittest

from battery_ir_tester.data.manager import DataManager, compute_sop_stats
from battery_ir_tester.measurement.internal_resistance import (
    InternalResistanceTester,
    TestConfig,
    compute_multi_load_summary,
    parse_load_values,
)


class FakeClock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def sleep(self, dt: float):
        self.now += dt


class FakeController:
    def __init__(
        self,
        clock: FakeClock,
        v_idle: float = 3.423,
        v_load_fn=None,
        i_load_fn=None,
        measure_time: float = 0.15,
        fail_measure: bool = False,
    ):
        self.clock = clock
        self.it8811_connected = True
        self.dmm6500_connected = True
        self.keysight_34461a_connected = True

        self.v_idle = v_idle
        self.v_load_fn = v_load_fn or (lambda mode, val: 3.420)
        self.i_load_fn = i_load_fn or (lambda mode, val: 0.00047)
        self.measure_time = measure_time
        self.fail_measure = fail_measure

        self.mode = None
        self.current_a = None
        self.resistance_ohm = None
        self.input_on = False
        self.events = []

    def set_load_mode(self, mode):
        self.mode = mode
        self.events.append(("mode", mode))
        return True, f"mode={mode}"

    def set_load_current(self, current_a):
        self.current_a = current_a
        self.events.append(("curr", current_a))
        return True, f"curr={current_a}"

    def set_resistance(self, value):
        self.resistance_ohm = float(value)
        self.events.append(("res", float(value)))
        return True, f"res={value}"

    def set_load_input(self, on: bool, fast: bool = False):
        self.input_on = on
        self.events.append(("inp", on, fast, round(self.clock(), 4)))
        return True, "ok"

    def get_voltage(self):
        self.clock.sleep(0.05)
        return True, str(self.v_idle)

    def measure_voltage_and_current(self, timeout=2.0):
        self.clock.sleep(self.measure_time)
        if self.fail_measure:
            raise RuntimeError("Simulated VISA I/O failure")
        val = self.current_a if self.mode == "CC" else self.resistance_ohm
        return {
            "voltage": (True, self.v_load_fn(self.mode, val)),
            "current": (True, self.i_load_fn(self.mode, val)),
        }


class TestInternalResistanceSOP624(unittest.TestCase):
    def test_sop_example_calculation_and_timing(self):
        """SOP 6.2.4 p.20 示例: V_idle=3.423V, V_load=3.42V, I=0.47mA => Ri=6.38Ω"""
        clock = FakeClock()
        ctrl = FakeController(clock, v_idle=3.423, measure_time=0.15)
        tester = InternalResistanceTester(ctrl, clock=clock, sleeper=clock.sleep)

        cfg = TestConfig(load_mode="CC", load_values=[0.47], load_delay_s=1.0, max_load_duration_s=2.0)
        ok, records, msg = tester.run_test("DUT-001", cfg)

        self.assertTrue(ok, msg)
        self.assertEqual(len(records), 1)
        rec = records[0]
        self.assertAlmostEqual(rec.r_internal_ohm, (3.423 - 3.420) / 0.00047, places=4)
        self.assertAlmostEqual(rec.r_internal_ohm, 6.3829787, places=4)
        self.assertAlmostEqual(rec.delta_v_mv, 3.0, places=4)
        self.assertAlmostEqual(rec.load_duration_s, 1.15, places=2)
        self.assertEqual(rec.status, "PASS")
        self.assertFalse(ctrl.input_on)

    def test_load_always_disconnected_on_exception(self):
        """异常时必须在 finally 中立即断开电子负载"""
        clock = FakeClock()
        ctrl = FakeController(clock, fail_measure=True)
        tester = InternalResistanceTester(ctrl, clock=clock, sleeper=clock.sleep)

        cfg = TestConfig(load_mode="CC", load_values=[30.0])
        with self.assertRaises(RuntimeError):
            tester.run_test("DUT-ERR", cfg)
        self.assertFalse(ctrl.input_on)

    def test_timeout_warning_when_exceeding_2s(self):
        """通电时长超过 2.0s 时标记 WARN"""
        clock = FakeClock()
        ctrl = FakeController(
            clock,
            v_idle=3.300,
            v_load_fn=lambda m, v: 3.000,
            i_load_fn=lambda m, v: 0.030,
            measure_time=1.25,  # 1.0s delay + 1.25s measure = 2.25s > 2.0s
        )
        tester = InternalResistanceTester(ctrl, clock=clock, sleeper=clock.sleep)
        cfg = TestConfig(load_mode="CC", load_values=[30.0], load_delay_s=1.0, max_load_duration_s=2.0)

        ok, records, _ = tester.run_test("DUT-SLOW", cfg)
        self.assertTrue(ok)
        self.assertEqual(records[0].status, "WARN")
        self.assertIn("通电超时", records[0].note)

    def test_negative_current_detected_as_fail(self):
        """电流表反接（负电流）时应标记 FAIL 而不是算出负内阻"""
        clock = FakeClock()
        ctrl = FakeController(
            clock,
            v_idle=3.300,
            v_load_fn=lambda m, v: 3.100,
            i_load_fn=lambda m, v: -0.030,
        )
        tester = InternalResistanceTester(ctrl, clock=clock, sleeper=clock.sleep)
        ok, records, _ = tester.run_test("DUT-REV", TestConfig(load_mode="CC", load_values=[30.0]))
        self.assertTrue(ok)
        self.assertIsNone(records[0].r_internal_ohm)
        self.assertEqual(records[0].status, "FAIL")
        self.assertIn("极性", records[0].note)

    def test_multi_load_and_cr_mode(self):
        """多档位负载测量与一致性汇总（SOP 6.2.4 p.20）"""
        clock = FakeClock()
        # 模拟固定内阻 5.0 Ω 的电池
        r_true = 5.0
        v_oc = 3.300

        def v_load_fn(mode, val):
            i_a = val if mode == "CC" else v_oc / (val + r_true)
            return v_oc - i_a * r_true

        def i_load_fn(mode, val):
            return val if mode == "CC" else v_oc / (val + r_true)

        ctrl = FakeController(clock, v_idle=v_oc, v_load_fn=v_load_fn, i_load_fn=i_load_fn)
        tester = InternalResistanceTester(ctrl, clock=clock, sleeper=clock.sleep)

        cfg = TestConfig(load_mode="CC", load_values=[30.0, 60.0, 100.0], rest_between_loads_s=1.0)
        ok, records, _ = tester.run_test("DUT-MULTI", cfg)
        self.assertTrue(ok)
        self.assertEqual(len(records), 3)
        for r in records:
            self.assertAlmostEqual(r.r_internal_ohm, 5.0, places=5)

        summary = compute_multi_load_summary(records)
        self.assertIsNotNone(summary)
        self.assertAlmostEqual(summary["mean_ri_ohm"], 5.0, places=5)
        self.assertAlmostEqual(summary["spread_ri_ohm"], 0.0, places=5)
        self.assertEqual(len(summary["pairwise_ri_ohm"]), 2)
        for pr in summary["pairwise_ri_ohm"]:
            self.assertAlmostEqual(pr, 5.0, places=5)

    def test_sop_limits_pass_and_fail(self):
        """SOP 7.2 可选限值判定"""
        clock = FakeClock()
        ctrl = FakeController(
            clock,
            v_idle=3.10,
            v_load_fn=lambda m, v: 2.75,
            i_load_fn=lambda m, v: 0.030,
        )
        tester = InternalResistanceTester(ctrl, clock=clock, sleeper=clock.sleep)
        cfg = TestConfig(
            load_mode="CC",
            load_values=[30.0],
            ocv_min_v=3.2,
            ocv_max_v=3.5,
            vload_min_v=2.8,
            ri_max_ohm=10.0,
        )
        ok, records, _ = tester.run_test("DUT-LIM", cfg)
        self.assertTrue(ok)
        self.assertEqual(records[0].status, "FAIL")
        self.assertIn("V_idle<3.2V", records[0].note)
        self.assertIn("V_load<2.8V", records[0].note)
        self.assertIn("Ri>10.0Ω", records[0].note)

    def test_data_manager_stats_and_csv_export(self):
        """SOP 第 6 章统计计算与 CSV 导出验证"""
        dm = DataManager()
        clock = FakeClock()
        for idx, ri in enumerate([4.0, 5.0, 6.0], start=1):
            ctrl = FakeController(
                clock,
                v_idle=3.30,
                v_load_fn=lambda m, v, r=ri: 3.30 - 0.030 * r,
                i_load_fn=lambda m, v: 0.030,
            )
            tester = InternalResistanceTester(ctrl, clock=clock, sleeper=clock.sleep)
            ok, recs, _ = tester.run_test(f"DUT-{idx:03d}", TestConfig(load_values=[30.0]))
            self.assertTrue(ok)
            dm.add_record(recs[0])

        st = dm.get_ri_statistics()
        self.assertEqual(st["count"], 3)
        self.assertAlmostEqual(st["mean"], 5.0, places=5)
        self.assertAlmostEqual(st["median"], 5.0, places=5)
        self.assertAlmostEqual(st["std"], 1.0, places=5)
        self.assertAlmostEqual(st["mu_minus_2sigma"], 3.0, places=5)
        self.assertAlmostEqual(st["mu_plus_3sigma"], 8.0, places=5)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "out.csv")
            ok, _, saved = dm.save_to_csv(path)
            self.assertTrue(ok)
            self.assertTrue(os.path.exists(saved))
            with open(saved, "r", encoding="utf-8-sig") as f:
                rows = list(csv.reader(f))
            self.assertEqual(rows[0][0], "样品编号")
            self.assertEqual(rows[1][0], "DUT-001")
            self.assertTrue(any("SOP 统计汇总" in ",".join(r) for r in rows))

    def test_parse_load_values(self):
        self.assertEqual(parse_load_values("30, 60，100; 150"), [30.0, 60.0, 100.0, 150.0])
        with self.assertRaises(ValueError):
            parse_load_values("")
        with self.assertRaises(ValueError):
            parse_load_values("-10")


if __name__ == "__main__":
    unittest.main()
