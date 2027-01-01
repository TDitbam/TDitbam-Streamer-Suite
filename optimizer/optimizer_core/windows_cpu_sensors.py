"""CPU clocks, usage and package power from Windows' own performance counters (PDH).

No other program and no administrator rights are needed. Windows has no usable CPU
temperature: its thermal zones often report a fixed value, so none is returned."""

import ctypes as ct
import os
from ctypes import wintypes as wt
from threading import Lock

from .cpu_stability_telemetry import SAMPLE_MAX_AGE

SOURCE = "Windows"
MIN_INTERVAL = 1.0  # clocks are averages between two collections
COUNTERS = {
    "performance": r"\Processor Information(*)\% Processor Performance",
    "frequency": r"\Processor Information(*)\Processor Frequency",
    "usage": r"\Processor Information(*)\% Processor Utility",
    "power": r"\Energy Meter(*)\Power",  # missing on some PCs
}
PDH_FMT_DOUBLE, PDH_FMT_NOCAP100 = 0x200, 0x8000
PDH_MORE_DATA = 0x800007D2


class _Value(ct.Structure):
    _fields_ = [("status", wt.DWORD), ("number", ct.c_double)]


class _Item(ct.Structure):
    _fields_ = [("name", wt.LPWSTR), ("value", _Value)]


class PdhQuery:
    """One open query; ``collect`` returns {counter: {instance: value}}."""

    def __init__(self):
        self.api = ct.WinDLL("pdh")
        self.api.PdhOpenQueryW.argtypes = [wt.LPCWSTR, ct.c_size_t, ct.POINTER(wt.HANDLE)]
        self.api.PdhAddEnglishCounterW.argtypes = [wt.HANDLE, wt.LPCWSTR, ct.c_size_t, ct.POINTER(wt.HANDLE)]
        self.api.PdhCollectQueryData.argtypes = [wt.HANDLE]
        self.api.PdhGetFormattedCounterArrayW.argtypes = [
            wt.HANDLE, wt.DWORD, ct.POINTER(wt.DWORD), ct.POINTER(wt.DWORD), ct.c_void_p]
        for name in ("PdhOpenQueryW", "PdhAddEnglishCounterW", "PdhCollectQueryData", "PdhGetFormattedCounterArrayW"):
            getattr(self.api, name).restype = wt.DWORD
        self.query = wt.HANDLE()
        self._check("PdhOpenQuery", self.api.PdhOpenQueryW(None, 0, ct.byref(self.query)))
        self.counters = {}
        for key, path in COUNTERS.items():
            counter = wt.HANDLE()
            result = self.api.PdhAddEnglishCounterW(self.query, path, 0, ct.byref(counter))
            if key != "power":
                self._check(path, result)
            if not result:
                self.counters[key] = counter

    @staticmethod
    def _check(operation, result):
        if result:
            raise OSError(f"{operation}: PDH error {result:#x}")

    def collect(self):
        self._check("PdhCollectQueryData", self.api.PdhCollectQueryData(self.query))
        return {key: self._values(counter) for key, counter in self.counters.items()}

    def _values(self, counter):
        size, count = wt.DWORD(0), wt.DWORD(0)
        flags = PDH_FMT_DOUBLE | PDH_FMT_NOCAP100
        if self.api.PdhGetFormattedCounterArrayW(counter, flags, ct.byref(size), ct.byref(count), None) != PDH_MORE_DATA:
            return {}  # rates have no value after the first collection
        buffer = (ct.c_uint64 * (size.value // 8 + 1))()
        if self.api.PdhGetFormattedCounterArrayW(counter, flags, ct.byref(size), ct.byref(count), buffer):
            return {}
        items = ct.cast(buffer, ct.POINTER(_Item))
        # Status 0 and 1 are PDH_CSTATUS_VALID_DATA and PDH_CSTATUS_NEW_DATA.
        return {items[i].name: items[i].value.number for i in range(count.value) if items[i].value.status in (0, 1)}


def build_sample(values, now):
    """Turn counter values into the sample that Live Trim and the page use; None without clocks."""
    performance, frequency = values.get("performance", {}), values.get("frequency", {})
    clocks = {name: round(percent / 100 * frequency[name]) for name, percent in performance.items() if name in frequency}
    logical = {}
    for name, clock in clocks.items():
        group, _, number = name.partition(",")
        if group.isdigit() and number.isdigit():  # "0,_Total" and "_Total" are averages
            logical[str(int(group) * 64 + int(number))] = clock
    if not logical or max(logical.values()) <= 0:
        return None
    sample = {"timestamp": now, "logical_clocks_mhz": logical, "cpu_clock_mhz": max(logical.values())}
    usage = values.get("usage", {}).get("_Total")
    if usage is not None:
        sample["cpu_usage_percent"] = min(100.0, usage)  # turbo counts above 100
    power = [milliwatts for name, milliwatts in values.get("power", {}).items() if name.upper().endswith("_PKG")]
    if power and sum(power) > 0:
        sample["cpu_package_power_w"] = sum(power) / 1000
    return sample


class WindowsCpuSensors:
    """Shared by Live Trim and the CPU Stability page: both get the same latest sample."""

    def __init__(self, logger, query=PdhQuery):
        self.logger = logger
        self._open = query
        self._query = None
        self._failed = os.name != "nt" and query is PdhQuery
        self._warned = False
        self._at = None
        self._last = None
        self._lock = Lock()

    def sample(self, now):
        with self._lock:
            if self._failed or (self._at is not None and 0 <= now - self._at < MIN_INTERVAL):
                return self._last
            try:
                if self._query is None:
                    self._query = self._open()
                values = self._query.collect()
            except (OSError, AttributeError) as error:
                if not self._warned:
                    self._warned = True
                    self.logger.warning("Windows CPU counters are unavailable: %s", error)
                # Without a query they do not exist here; one failed read is tried again.
                self._failed = self._query is None
                return self._recent(now)
            # After a pause the average would cover all of it: only start a new one.
            usable = self._at is not None and 0 < now - self._at <= SAMPLE_MAX_AGE
            self._at = now
            self._last = (build_sample(values, now) or self._recent(now)) if usable else None
            return self._last

    def _recent(self, now):
        """The last sample while it is still fresh; its timestamp shows its age."""
        if self._last and 0 <= now - self._last["timestamp"] <= SAMPLE_MAX_AGE:
            return self._last
        return None
