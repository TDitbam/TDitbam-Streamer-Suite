"""Streamer Suite keeps itself on the E-Cores, or on the first core."""

import os
import struct
import subprocess
import sys
import unittest

from core.own_cores import E_CORES, FIRST_CORE, pick_cores

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def cpu_set(cpu_id, efficiency=0, core=0, logical=0, group=0, size=32, kind=0):
    return struct.pack("<IIIHBBBBB", size, kind, cpu_id, group, logical, core, 0, 0, efficiency).ljust(size, b"\0")


class OwnCoresTests(unittest.TestCase):
    def test_hybrid_cpu_uses_only_the_e_cores(self):
        data = cpu_set(256, 1) + cpu_set(257, 1) + cpu_set(258, 0) + cpu_set(259, 0)
        self.assertEqual(pick_cores(data), (E_CORES, [258, 259]))

    def test_longer_and_unknown_entries_are_stepped_over(self):
        data = cpu_set(256, 1, size=40) + cpu_set(999, 0, kind=7) + cpu_set(258, 0, size=40)
        self.assertEqual(pick_cores(data), (E_CORES, [258]))

    def test_without_e_cores_both_threads_of_the_first_core(self):
        data = b"".join(cpu_set(256 + n, core=n // 2 * 2, logical=n) for n in range(8))
        self.assertEqual(pick_cores(data), (FIRST_CORE, [256, 257]))

    def test_without_e_cores_and_smt_only_the_first_core(self):
        data = b"".join(cpu_set(256 + n, core=n, logical=n) for n in range(6))
        self.assertEqual(pick_cores(data), (FIRST_CORE, [256]))

    def test_first_core_of_the_first_group_in_any_order(self):
        data = cpu_set(320, group=1) + cpu_set(257, core=1, logical=1) + cpu_set(256)
        self.assertEqual(pick_cores(data), (FIRST_CORE, [256]))

    def test_no_information_changes_nothing(self):
        self.assertEqual(pick_cores(b""), ("", []))

    @unittest.skipUnless(os.name == "nt", "Windows only")
    def test_affinity_stays_open_so_started_programs_are_not_limited(self):
        # In a separate process: the test run itself must keep all its cores.
        code = ("import psutil; from core.own_cores import limit_own_cores; p = psutil.Process(); "
                "before = p.cpu_affinity(); limit_own_cores(); assert p.cpu_affinity() == before")
        result = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
