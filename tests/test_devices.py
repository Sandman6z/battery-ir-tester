"""设备驱动、线程锁与控制器的无硬件单元测试。"""
import threading
import unittest
from unittest.mock import MagicMock, patch

from battery_ir_tester.device.controller import DeviceController
from battery_ir_tester.device.load import IT8811
from battery_ir_tester.device.multimeter import DMM6500, Keysight34461A


class _FakeVisaInstrument:
    def __init__(self, responses=None):
        self.timeout = 3000
        self.writes = []
        self.queries = []
        self.responses = responses or {}
        self.closed = False
        self.read_termination = None
        self.write_termination = None

    def write(self, cmd):
        self.writes.append(cmd)
        return len(cmd)

    def query(self, cmd):
        self.queries.append(cmd)
        val = self.responses.get(cmd, "OK")
        if isinstance(val, Exception):
            raise val
        return val

    def close(self):
        self.closed = True


class _FakeRM:
    def __init__(self, dev):
        self.dev = dev

    def open_resource(self, resource):
        return self.dev


class TestDeviceDrivers(unittest.TestCase):
    def test_base_socket_termination_and_connect(self):
        dev = _FakeVisaInstrument({"*IDN?": "KEITHLEY,MODEL DMM6500,04530412,1.7.17a\n"})
        dmm = DMM6500(_FakeRM(dev), "TCPIP0::192.168.1.50::5025::SOCKET")
        ok, _ = dmm.connect()
        self.assertTrue(ok)
        self.assertEqual(dev.read_termination, "\n")
        self.assertEqual(dev.write_termination, "\n")
        self.assertIn("FUNCTION 'VOLTage:DC'", dev.writes)
        dmm.disconnect()
        self.assertTrue(dev.closed)
        self.assertFalse(dmm.connected)

    def test_keysight_dci_init_and_current(self):
        dev = _FakeVisaInstrument({
            "*IDN?": "Keysight Technologies,34461A,MY64015943,A.03",
            "MEAS:CURR:DC?": "0.03125\n",
        })
        ks = Keysight34461A(_FakeRM(dev), "TCPIP0::192.168.1.51::inst0::INSTR")
        ok, _ = ks.connect()
        self.assertTrue(ok)
        self.assertIn("FUNCTION 'CURRent:DC'", dev.writes)
        ok_i, val = ks.get_current()
        self.assertTrue(ok_i)
        self.assertEqual(val, "0.03125")

    def test_it8811_init_cr_and_fast_input(self):
        dev = _FakeVisaInstrument({"*IDN?": "ITECH Ltd.,IT8811,800831011776870010,1.39"})
        load = IT8811(_FakeRM(dev), "USB0::0x2EC7::0x8800::800831011776870010::0::INSTR")
        with patch("battery_ir_tester.device.load.time.sleep"):
            ok, _ = load.connect()
        self.assertTrue(ok)
        self.assertEqual(dev.writes[:2], ["INP 0", "FUNC RES"])
        dev.writes.clear()
        ok, _ = load.set_input_fast(True)
        self.assertTrue(ok)
        self.assertEqual(dev.writes, ["INP 1"])
        self.assertEqual(dev.queries, ["*IDN?"])  # 无阻塞 INP? 查询

    def test_it8811_get_value_restores_timeout_under_lock(self):
        dev = _FakeVisaInstrument({"RES?": TimeoutError("timeout")})
        load = IT8811(_FakeRM(dev), "USB0::x::INSTR", timeout=3000)
        load.instrument = dev
        ok, _ = load.get_value("CR")
        self.assertFalse(ok)
        self.assertEqual(dev.timeout, 3000)  # 超时后必须恢复原超时

    def test_it8811_get_value_when_closed(self):
        load = IT8811(_FakeRM(_FakeVisaInstrument()), "USB0::x::INSTR")
        ok, _ = load.get_value("CR")
        self.assertFalse(ok)

    def test_io_lock_serializes_concurrent_calls(self):
        load = IT8811(_FakeRM(_FakeVisaInstrument()), "USB0::x::INSTR")
        dev = _FakeVisaInstrument({"RES?": "100"})
        load.instrument = dev
        errors = []

        def worker():
            try:
                for _ in range(50):
                    load.set_input_fast(False)
                    load.get_value("CR")
            except Exception as e:
                errors.append(e)

        threads = [threading.Thread(target=worker) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])

    def test_controller_parallel_measure_vi(self):
        with patch("battery_ir_tester.device.controller.pyvisa.ResourceManager"):
            ctrl = DeviceController()
        ctrl.dmm6500 = MagicMock(connected=True)
        ctrl.dmm6500.get_voltage.return_value = (True, "3.420")
        ctrl.keysight_34461a = MagicMock(connected=True)
        ctrl.keysight_34461a.get_current.return_value = (True, "0.0342")
        res = ctrl.measure_voltage_and_current(timeout=1.0)
        self.assertEqual(res["voltage"], (True, 3.42))
        self.assertEqual(res["current"], (True, 0.0342))


if __name__ == "__main__":
    unittest.main()
