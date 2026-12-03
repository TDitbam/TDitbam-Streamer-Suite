import struct
import unittest

from optimizer.optimizer_core.hwinfo_sensors import HEADER, parse_hwinfo_sensors


def snapshot():
    groups = [b"CPU [#0]: Intel Core i5", b"CPU [#0]: Intel Core i5: DTS", b"GPU [#0]: Graphics"]
    rows = [(6, 0, b"Average Effective Clock", b"MHz", 958.0),
            (6, 0, b"Core Clock", b"MHz", 3000.0),
            (1, 1, b"CPU Package", b"C", 77.0),
            (8, 1, b"Package/Ring Thermal Throttling", b"Yes/No", 0.0),
            (8, 1, b"Package/Ring Power Limit Exceeded", b"Yes/No", 1.0),
            (8, 2, b"Package/Ring Thermal Throttling", b"Yes/No", 1.0)]
    row_offset = 48 + len(groups) * 392
    buf = bytearray(row_offset + len(rows) * 460)
    HEADER.pack_into(buf, 0, b"HWiS", 2, 1, 1000, 48, 392, len(groups), row_offset, 460, len(rows))
    for i, name in enumerate(groups):
        struct.pack_into("<128s", buf, 48 + i * 392 + 8, name)
    for i, (kind, group, label, unit, value) in enumerate(rows):
        pos = row_offset + i * 460
        struct.pack_into("<III128s", buf, pos, kind, group, i, label)
        struct.pack_into("<16sd", buf, pos + 268, unit, value)
    return buf


class HwinfoTests(unittest.TestCase):
    def test_current_cpu_readings_and_package_flags(self):
        self.assertEqual(parse_hwinfo_sensors(snapshot(), 1001), {
            "effective_clock_mhz": 958, "thermal_throttling": False,
            "power_limit_throttling": True, "cpu_temperature_c": 77,
        })

    def test_rejects_stale_or_malformed_views(self):
        buf = snapshot()
        for data, now in ((buf, 1010), (buf, 999), (buf[:-1], 1000), (b"", 1000)):
            self.assertEqual(parse_hwinfo_sensors(data, now), {})
        struct.pack_into("<I", buf, 40, 0xffffffff)
        self.assertEqual(parse_hwinfo_sensors(buf, 1000), {})
