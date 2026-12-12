"""Cross-platform single-instance guard for Streamer Suite."""

import ctypes
import os
import tempfile


# Full access for the signed-in user, SYSTEM and Administrators, with a low
# integrity label. The app may run elevated or not, and Windows blocks a
# normal-user process from opening an elevated process's objects unless the
# label allows it. Without this, a second normal launch could neither detect
# an elevated copy nor ask it to show its window.
_SHARED_OBJECT_SDDL = "D:(A;;GA;;;OW)(A;;GA;;;SY)(A;;GA;;;BA)(A;;GA;;;IU)S:(ML;;NW;;;LW)"


class _SecurityAttributes(ctypes.Structure):
    _fields_ = [
        ("nLength", ctypes.c_ulong),
        ("lpSecurityDescriptor", ctypes.c_void_p),
        ("bInheritHandle", ctypes.c_int),
    ]


def _shared_security_attributes():
    """SECURITY_ATTRIBUTES for objects both elevated and normal copies open.

    Returns (attributes, descriptor) or (None, None) when Windows cannot build
    it; the caller then uses the default security.
    """
    try:
        advapi32 = ctypes.windll.advapi32
        descriptor = ctypes.c_void_p()
        convert = advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW
        convert.argtypes = [ctypes.c_wchar_p, ctypes.c_ulong, ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p]
        convert.restype = ctypes.c_int
        if not convert(_SHARED_OBJECT_SDDL, 1, ctypes.byref(descriptor), None):
            return None, None
    except (AttributeError, OSError):
        return None, None
    attributes = _SecurityAttributes(ctypes.sizeof(_SecurityAttributes), descriptor.value, 0)
    return attributes, descriptor


class SingleInstance:
    """Hold an OS-level lock for the lifetime of the application process."""

    WINDOWS_ALREADY_EXISTS = 183
    WINDOWS_ACCESS_DENIED = 5

    def __init__(self, name="TDitbamStreamerSuite"):
        self.name = name
        self._handle = None
        self._activation_event = None
        self._lock_file = None

    def acquire(self):
        if os.name == "nt":
            kernel32 = ctypes.windll.kernel32
            attributes, descriptor = _shared_security_attributes()
            security = ctypes.byref(attributes) if attributes is not None else None
            try:
                kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
                kernel32.CreateMutexW.restype = ctypes.c_void_p
                self._handle = kernel32.CreateMutexW(security, True, f"Local\\{self.name}.SingleInstance")
                if not self._handle:
                    if kernel32.GetLastError() == self.WINDOWS_ACCESS_DENIED:
                        # An elevated copy created the lock before this
                        # version shared it with normal-user launches.
                        return False
                    raise ctypes.WinError()
                mutex_already_exists = kernel32.GetLastError() == self.WINDOWS_ALREADY_EXISTS
                kernel32.CreateEventW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_bool, ctypes.c_wchar_p]
                kernel32.CreateEventW.restype = ctypes.c_void_p
                self._activation_event = kernel32.CreateEventW(
                    security, False, False, f"Local\\{self.name}.ActivateWindow"
                )
            finally:
                if descriptor is not None:
                    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
                    kernel32.LocalFree(descriptor)
            if mutex_already_exists:
                if self._activation_event:
                    kernel32.SetEvent(self._activation_event)
                    kernel32.CloseHandle(self._activation_event)
                    self._activation_event = None
                kernel32.CloseHandle(self._handle)
                self._handle = None
                return False
            return True

        # The project is Windows-first, but keep development runs on POSIX
        # protected as well.
        import fcntl

        lock_path = os.path.join(tempfile.gettempdir(), f"{self.name}.lock")
        self._lock_file = open(lock_path, "a+")
        try:
            fcntl.flock(self._lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except BlockingIOError:
            self._lock_file.close()
            self._lock_file = None
            return False

    def activation_requested(self):
        """Consume a request from a duplicate launch to show the main window."""
        if os.name != "nt" or not self._activation_event:
            return False
        return ctypes.windll.kernel32.WaitForSingleObject(self._activation_event, 0) == 0

    def release(self):
        if os.name == "nt" and self._handle:
            ctypes.windll.kernel32.ReleaseMutex(self._handle)
            ctypes.windll.kernel32.CloseHandle(self._handle)
            self._handle = None
            if self._activation_event:
                ctypes.windll.kernel32.CloseHandle(self._activation_event)
                self._activation_event = None
        elif self._lock_file:
            import fcntl

            fcntl.flock(self._lock_file.fileno(), fcntl.LOCK_UN)
            self._lock_file.close()
            self._lock_file = None
