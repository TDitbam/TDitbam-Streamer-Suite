"""Windows AC plan access and CPU inventory for the stability engine."""

import ctypes as ct
import os
import re
from ctypes import wintypes as wt
from uuid import UUID

from .cpu_topology import get_cpu_topology_windows


SUBGROUP = "54533251-82be-4824-96c1-47b60b740d00"
# Each tuple is ordered by Windows processor efficiency class (0, 1, 2).
SETTINGS = {
    "frequency": ("75b0ae3f-bce0-45a7-8c89-c9611c25e100",
                  "75b0ae3f-bce0-45a7-8c89-c9611c25e101",
                  "75b0ae3f-bce0-45a7-8c89-c9611c25e102"),
    "min_state": ("893dee8e-2bef-41e0-89c6-b55d0929964c",
                  "893dee8e-2bef-41e0-89c6-b55d0929964d",
                  "893dee8e-2bef-41e0-89c6-b55d0929964e"),
    "max_state": ("bc5038f7-23e0-4960-96da-33abaf5935ec",
                  "bc5038f7-23e0-4960-96da-33abaf5935ed",
                  "bc5038f7-23e0-4960-96da-33abaf5935ee"),
    "epp": ("36687f9e-e3a5-4dbf-b1dc-15eb381c6863",
            "36687f9e-e3a5-4dbf-b1dc-15eb381c6864",
            "36687f9e-e3a5-4dbf-b1dc-15eb381c6865"),
}
KNOWN_SETTINGS = frozenset(guid for group in SETTINGS.values() for guid in group)

# Published vendor turbo specifications, in MHz. Match the full SKU token
# and require matching Windows topology before using these values.
TURBO_SPECS = {
    ("GenuineIntel", "155h", (0, 1, 2)): (2500, 3800, 4800),
    ("GenuineIntel", "i5-13500hx", (0, 1)): (3500, 4700),
    ("GenuineIntel", "i3-14100", (0,)): (4700,),
    ("GenuineIntel", "i7-12700k", (0, 1)): (3800, 4900),
    ("GenuineIntel", "i7-12700", (0, 1)): (3600, 4800),
    ("GenuineIntel", "i5-14600k", (0, 1)): (4000, 5300),
    ("GenuineIntel", "i7-14700k", (0, 1)): (4300, 5500),
    ("GenuineIntel", "i7-14700kf", (0, 1)): (4300, 5500),
    ("GenuineIntel", "i9-14900k", (0, 1)): (4400, 5600),
    ("AuthenticAMD", "7800x3d", (0,)): (5000,),
    ("AuthenticAMD", "9700x", (0,)): (5500,),
}


def detect_cpu():
    from .cpu_stability import Hardware

    if os.name != "nt":
        return Hardware("N/A", (), (), {})
    import winreg

    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                       r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
        model = winreg.QueryValueEx(key, "ProcessorNameString")[0].strip()
        vendor = winreg.QueryValueEx(key, "VendorIdentifier")[0]

    topology = get_cpu_topology_windows() or []
    group_cores = {}
    for cores, efficiency_class in topology:
        group_cores.setdefault(efficiency_class, []).extend(cores)
    classes = tuple(sorted(group_cores))
    maxima = ()
    for (spec_vendor, sku, spec_classes), frequencies in TURBO_SPECS.items():
        if vendor == spec_vendor and classes == spec_classes and re.search(
            rf"(?<![\w-]){sku}(?![\w-])", model, re.IGNORECASE
        ):
            maxima = frequencies
            break
    return Hardware(model, classes, maxima, group_cores, platform_role())


def platform_role():
    # POWER_PLATFORM_ROLE_V2 and documented enum values from the Windows SDK.
    try:
        role = ct.windll.powrprof.PowerDeterminePlatformRoleEx(2)
    except (AttributeError, OSError):
        return "Unknown"
    return {1: "Desktop", 2: "Laptop", 3: "Desktop", 8: "Laptop"}.get(role, "Unknown")


class SYSTEM_POWER_STATUS(ct.Structure):
    _fields_ = [
        ("ACLineStatus", wt.BYTE),
        ("BatteryFlag", wt.BYTE),
        ("BatteryLifePercent", wt.BYTE),
        ("SystemStatusFlag", wt.BYTE),
        ("BatteryLifeTime", wt.DWORD),
        ("BatteryFullLifeTime", wt.DWORD),
    ]


class WindowsPower:
    def __init__(self):
        self.api = ct.WinDLL("powrprof") if os.name == "nt" else None
        if self.api is None:
            return
        pointer = ct.c_void_p
        self.api.PowerGetActiveScheme.argtypes = [pointer, ct.POINTER(pointer)]
        self.api.PowerSetActiveScheme.argtypes = [pointer, pointer]
        self.api.PowerReadACValueIndex.argtypes = [pointer, pointer, pointer, pointer,
                                                   ct.POINTER(wt.DWORD)]
        self.api.PowerWriteACValueIndex.argtypes = [pointer, pointer, pointer, pointer,
                                                    wt.DWORD]
        self.free = ct.windll.kernel32.LocalFree
        self.free.argtypes = [pointer]
        self.free.restype = pointer

    @staticmethod
    def _guid(value):
        return (ct.c_ubyte * 16).from_buffer_copy(UUID(value).bytes_le)

    @staticmethod
    def _check(operation, result):
        if result:
            raise OSError(f"{operation}: Windows error {result}")

    def require_admin(self):
        if self.api is None:
            raise ValueError("Unsupported")
        if not ct.windll.shell32.IsUserAnAdmin():
            raise PermissionError("Administrator privileges are required")

    def active_plan(self):
        if self.api is None:
            raise ValueError("Unsupported")
        plan = ct.c_void_p()
        self._check("PowerGetActiveScheme", self.api.PowerGetActiveScheme(None, ct.byref(plan)))
        try:
            return str(UUID(bytes_le=ct.string_at(plan, 16)))
        finally:
            self.free(plan)

    def read(self, plan, setting):
        value = wt.DWORD()
        self._check("PowerReadACValueIndex", self.api.PowerReadACValueIndex(
            None, self._guid(plan), self._guid(SUBGROUP), self._guid(setting), ct.byref(value)
        ))
        return value.value

    def write(self, plan, setting, value):
        self._check("PowerWriteACValueIndex", self.api.PowerWriteACValueIndex(
            None, self._guid(plan), self._guid(SUBGROUP), self._guid(setting), value
        ))

    def activate(self, plan):
        self._check("PowerSetActiveScheme", self.api.PowerSetActiveScheme(None, self._guid(plan)))

    def on_ac(self):
        status = SYSTEM_POWER_STATUS()
        return bool(self.api is not None
                    and ct.windll.kernel32.GetSystemPowerStatus(ct.byref(status))
                    and status.ACLineStatus == 1)

    def clocks(self, hardware):
        """Windows-reported throttle-based clock estimates, for one processor group."""
        if self.api is None:
            return None, None
        cores = sorted(cpu for group in hardware.cores.values() for cpu in group)
        if not cores or cores != list(range(len(cores))) or cores[-1] >= 64:
            return None, None
        # PROCESSOR_POWER_INFORMATION consists of six ULONG fields.
        samples = ((wt.ULONG * 6) * len(cores))()
        if self.api.CallNtPowerInformation(11, None, 0, ct.byref(samples), ct.sizeof(samples)):
            return None, None
        mhz = {row[0]: row[2] for row in samples if row[2] > 0}

        def average(group):
            available = [mhz[cpu] for cpu in group if cpu in mhz]
            return round(sum(available) / len(available)) if available else None

        p_class = hardware.classes[-1]
        return average(hardware.cores[p_class]), average(
            cpu for band in hardware.classes[:-1] for cpu in hardware.cores[band]
        )
