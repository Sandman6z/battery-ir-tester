"""Unit tests for model-specific test profiles (CP583083) and runner."""
import unittest

from battery_ir_tester.measurement.model_profiles import (
    BATTERY_MODEL_PROFILES,
    get_model_profile,
    list_model_ids,
)
from battery_ir_tester.measurement.model_runner import ModelProfileTestRunner


class FakeClock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def sleep(self, dt: float):
        self.now += max(0.0, dt)


class FakeController:
    def __init__(
        self,
        v_idle=3.50,
        v_load=3.10,
        i_load_a=0.80,
        fail_measure_on_call=None,
    ):
        self.it8811_connected = True
        self.dmm6500_connected = True
        self.keysight_34461a_connected = True
        self.v_idle = v_idle
        self.v_load = v_load
        self.i_load_a = i_load_a
        self.fail_measure_on_call = fail_measure_on_call
        self.load_events = []
        self.mode_set = None
        self.current_set_a = None
        self._measure_calls = 0

    def set_load_input(self, enabled: bool, fast: bool = False):
        self.load_events.append(("INP", enabled, fast))
        return True, "ok"

    def set_load_mode(self, mode: str):
        self.mode_set = mode
        return True, "ok"

    def set_load_current(self, current_a: float):
        self.current_set_a = current_a
        return True, "ok"

    def get_voltage(self):
        return True, str(self.v_idle)

    def measure_voltage_and_current(self, timeout=2.0):
        self._measure_calls += 1
        if self.fail_measure_on_call == self._measure_calls:
            raise RuntimeError("simulated VISA error")
        return {
            "voltage": (True, str(self.v_load)),
            "current": (True, str(self.i_load_a)),
        }


class TestModelProfiles(unittest.TestCase):
    def test_cp583083_profile_rules(self):
        self.assertIn("CP583083", list_model_ids())
        profile = get_model_profile("CP583083")
        self.assertIsNotNone(profile)
        self.assertEqual(profile.temperatures, ["常温", "0℃"])

        # 稳态内阻: 800 mA, 10 s, 最后 1 s
        self.assertEqual(profile.steady_state.current_ma, 800.0)
        self.assertEqual(profile.steady_state.duration_s, 10.0)
        self.assertEqual(profile.steady_state.sample_window_s, 1.0)

        # 脉冲内阻: 1 A, 0.2 s, ≥5 次, 常温 2min / 0℃ 5min, 示波器
        self.assertEqual(profile.pulse.current_ma, 1000.0)
        self.assertAlmostEqual(profile.pulse.pulse_duration_s, 0.2)
        self.assertEqual(profile.pulse.min_pulses, 5)
        self.assertEqual(profile.get_rest_interval_s("常温"), 120.0)
        self.assertEqual(profile.get_rest_interval_s("0℃"), 300.0)
        self.assertTrue(profile.pulse.require_oscilloscope)

        # 去钝化: 100~200 mA
        self.assertEqual(profile.depassivation.min_current_ma, 100.0)
        self.assertEqual(profile.depassivation.max_current_ma, 200.0)

    def test_steady_state_test_success_and_safety_off(self):
        clock = FakeClock()
        ctrl = FakeController(v_idle=3.50, v_load=3.10, i_load_a=0.80)
        runner = ModelProfileTestRunner(ctrl, clock=clock, sleeper=clock.sleep)
        profile = BATTERY_MODEL_PROFILES["CP583083"]

        ok, records, msg = runner.run_steady_state_test(
            sample_id="CP583083-001",
            profile=profile,
            temperature="常温",
        )
        self.assertTrue(ok, msg)
        self.assertEqual(len(records), 1)
        self.assertEqual(ctrl.mode_set, "CC")
        self.assertAlmostEqual(ctrl.current_set_a, 0.8)
        self.assertAlmostEqual(records[0].r_internal_ohm, 0.5, places=4)
        self.assertIn("CP583083", records[0].note)
        self.assertIn("常温", records[0].note)
        # Ensure load ended OFF
        self.assertEqual(ctrl.load_events[-1], ("INP", False, True))

    def test_steady_state_always_turns_off_on_exception(self):
        clock = FakeClock()
        ctrl = FakeController(fail_measure_on_call=1)
        runner = ModelProfileTestRunner(ctrl, clock=clock, sleeper=clock.sleep)
        profile = BATTERY_MODEL_PROFILES["CP583083"]

        with self.assertRaises(RuntimeError):
            runner.run_steady_state_test(
                sample_id="CP583083-ERR",
                profile=profile,
                temperature="0℃",
            )
        self.assertEqual(ctrl.load_events[-1], ("INP", False, True))

    def test_pulse_sequence_five_pulses_and_rest(self):
        clock = FakeClock()
        ctrl = FakeController(v_idle=3.50, v_load=3.00, i_load_a=1.00)
        runner = ModelProfileTestRunner(ctrl, clock=clock, sleeper=clock.sleep)
        profile = BATTERY_MODEL_PROFILES["CP583083"]

        ok, records, msg = runner.run_pulse_sequence(
            sample_id="CP583083-P1",
            profile=profile,
            temperature="0℃",
            pulse_count=5,
        )
        self.assertTrue(ok, msg)
        self.assertEqual(len(records), 5)
        self.assertEqual(ctrl.mode_set, "CC")
        self.assertAlmostEqual(ctrl.current_set_a, 1.0)
        self.assertAlmostEqual(records[0].r_internal_ohm, 0.5, places=4)
        self.assertIn("示波器", records[0].note)
        # 5 pulses (0.2s each) + 4 rests (300s each at 0℃) = 1201s
        self.assertAlmostEqual(clock.now, 5 * 0.2 + 4 * 300.0, delta=0.5)
        self.assertEqual(ctrl.load_events[-1], ("INP", False, True))

    def test_pulse_rejects_fewer_than_min(self):
        clock = FakeClock()
        ctrl = FakeController()
        runner = ModelProfileTestRunner(ctrl, clock=clock, sleeper=clock.sleep)
        profile = BATTERY_MODEL_PROFILES["CP583083"]

        ok, records, _ = runner.run_pulse_sequence(
            sample_id="CP583083-P2",
            profile=profile,
            temperature="常温",
            pulse_count=3,
        )
        self.assertFalse(ok)
        self.assertEqual(records, [])

    def test_depassivation_current_validation_and_stop(self):
        clock = FakeClock()
        ctrl = FakeController(v_idle=3.40, v_load=3.20, i_load_a=0.15)
        runner = ModelProfileTestRunner(ctrl, clock=clock, sleeper=clock.sleep)
        profile = BATTERY_MODEL_PROFILES["CP583083"]

        # Out of range rejected
        ok, _, _ = runner.run_depassivation(profile=profile, current_ma=50.0)
        self.assertFalse(ok)

        # Stops cleanly after 3 samples and turns load OFF
        calls = 0

        def should_stop():
            return calls >= 3

        def on_sample(_t, _v, _i):
            nonlocal calls
            calls += 1

        ok, samples, _ = runner.run_depassivation(
            profile=profile,
            current_ma=150.0,
            on_sample=on_sample,
            should_stop=should_stop,
        )
        self.assertTrue(ok)
        self.assertEqual(len(samples), 3)
        self.assertEqual(ctrl.load_events[-1], ("INP", False, True))


if __name__ == "__main__":
    unittest.main()
