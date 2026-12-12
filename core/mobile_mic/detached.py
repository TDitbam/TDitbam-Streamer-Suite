"""Start a program outside this app's process tree (Windows).

OBS "Application Audio Capture" records the chosen program *and every child
process it started*. scrcpy plays the phone microphone into "CABLE Input", so
when scrcpy is our child, capturing StreamerSuite.exe (for the TTS voice) also
records the microphone a second time.

``popen_outside_tree`` starts the program with the Windows shell (explorer)
as its parent (PROC_THREAD_ATTRIBUTE_PARENT_PROCESS), so its sound is no
longer part of our tree. stdout/stderr still come back to us through a pipe,
and the returned object behaves like ``subprocess.Popen`` for what this
package uses (pid, stdout, poll, wait, terminate, kill, returncode).

If anything is missing (not Windows, no shell window, access denied), it falls
back to a normal ``subprocess.Popen`` so the microphone still works.
"""

import io
import os
import subprocess

if os.name == "nt":
    import ctypes
    import msvcrt
    from ctypes import wintypes

    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _u32 = ctypes.WinDLL("user32", use_last_error=True)

    PROCESS_CREATE_PROCESS = 0x0080
    PROCESS_DUP_HANDLE = 0x0040
    DUPLICATE_SAME_ACCESS = 0x0002
    DUPLICATE_CLOSE_SOURCE = 0x0001
    EXTENDED_STARTUPINFO_PRESENT = 0x00080000
    CREATE_UNICODE_ENVIRONMENT = 0x00000400
    STARTF_USESTDHANDLES = 0x00000100
    PROC_THREAD_ATTRIBUTE_PARENT_PROCESS = 0x00020000
    PROC_THREAD_ATTRIBUTE_HANDLE_LIST = 0x00020002
    WAIT_OBJECT_0 = 0
    WAIT_TIMEOUT = 0x102
    INFINITE = 0xFFFFFFFF
    STILL_ACTIVE = 259
    GENERIC_READ = 0x80000000
    GENERIC_WRITE = 0x40000000
    FILE_SHARE_READ_WRITE = 0x3
    OPEN_EXISTING = 3
    INVALID_HANDLE_VALUE = wintypes.HANDLE(-1).value

    class SECURITY_ATTRIBUTES(ctypes.Structure):
        _fields_ = [("nLength", wintypes.DWORD), ("lpSecurityDescriptor", wintypes.LPVOID),
                    ("bInheritHandle", wintypes.BOOL)]

    class STARTUPINFOW(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("lpReserved", wintypes.LPWSTR), ("lpDesktop", wintypes.LPWSTR),
                    ("lpTitle", wintypes.LPWSTR), ("dwX", wintypes.DWORD), ("dwY", wintypes.DWORD),
                    ("dwXSize", wintypes.DWORD), ("dwYSize", wintypes.DWORD), ("dwXCountChars", wintypes.DWORD),
                    ("dwYCountChars", wintypes.DWORD), ("dwFillAttribute", wintypes.DWORD),
                    ("dwFlags", wintypes.DWORD), ("wShowWindow", wintypes.WORD), ("cbReserved2", wintypes.WORD),
                    ("lpReserved2", ctypes.c_void_p), ("hStdInput", wintypes.HANDLE),
                    ("hStdOutput", wintypes.HANDLE), ("hStdError", wintypes.HANDLE)]

    class STARTUPINFOEXW(ctypes.Structure):
        _fields_ = [("StartupInfo", STARTUPINFOW), ("lpAttributeList", ctypes.c_void_p)]

    class PROCESS_INFORMATION(ctypes.Structure):
        _fields_ = [("hProcess", wintypes.HANDLE), ("hThread", wintypes.HANDLE),
                    ("dwProcessId", wintypes.DWORD), ("dwThreadId", wintypes.DWORD)]

    _u32.GetShellWindow.restype = wintypes.HWND
    _u32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    _k32.OpenProcess.restype = wintypes.HANDLE
    _k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _k32.GetCurrentProcess.restype = wintypes.HANDLE
    _k32.CloseHandle.argtypes = [wintypes.HANDLE]
    _k32.CreatePipe.argtypes = [ctypes.POINTER(wintypes.HANDLE), ctypes.POINTER(wintypes.HANDLE),
                                ctypes.POINTER(SECURITY_ATTRIBUTES), wintypes.DWORD]
    _k32.CreateFileW.restype = wintypes.HANDLE
    _k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                                 wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    _k32.DuplicateHandle.argtypes = [wintypes.HANDLE, wintypes.HANDLE, wintypes.HANDLE,
                                     ctypes.POINTER(wintypes.HANDLE), wintypes.DWORD, wintypes.BOOL,
                                     wintypes.DWORD]
    _k32.InitializeProcThreadAttributeList.argtypes = [ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD,
                                                       ctypes.POINTER(ctypes.c_size_t)]
    _k32.UpdateProcThreadAttribute.argtypes = [ctypes.c_void_p, wintypes.DWORD, ctypes.c_size_t,
                                               ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p,
                                               ctypes.c_void_p]
    _k32.DeleteProcThreadAttributeList.argtypes = [ctypes.c_void_p]
    _k32.CreateProcessW.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.LPVOID, wintypes.LPVOID,
                                    wintypes.BOOL, wintypes.DWORD, wintypes.LPVOID, wintypes.LPCWSTR,
                                    ctypes.POINTER(STARTUPINFOEXW), ctypes.POINTER(PROCESS_INFORMATION)]
    _k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    _k32.WaitForSingleObject.restype = wintypes.DWORD
    _k32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    _k32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]


class DetachedProcess:
    """The part of ``subprocess.Popen`` this package uses, for a handle we own."""

    def __init__(self, args, handle, pid, stdout):
        self.args = args
        self.pid = pid
        self.stdin = None
        self.stdout = stdout
        self.stderr = None
        self.returncode = None
        self._handle = handle

    def poll(self):
        if self.returncode is None and self._handle:
            if _k32.WaitForSingleObject(self._handle, 0) == WAIT_OBJECT_0:
                self._collect()
        return self.returncode

    def wait(self, timeout=None):
        if self.returncode is not None:
            return self.returncode
        millis = INFINITE if timeout is None else max(0, int(timeout * 1000))
        if _k32.WaitForSingleObject(self._handle, millis) == WAIT_TIMEOUT:
            raise subprocess.TimeoutExpired(self.args, timeout)
        self._collect()
        return self.returncode

    def _collect(self):
        code = wintypes.DWORD()
        _k32.GetExitCodeProcess(self._handle, ctypes.byref(code))
        self.returncode = int(code.value)
        _k32.CloseHandle(self._handle)
        self._handle = None

    def terminate(self):
        if self.poll() is None:
            if not _k32.TerminateProcess(self._handle, 1) and self.poll() is None:
                raise OSError(ctypes.get_last_error(), "TerminateProcess failed")

    kill = terminate

    def __del__(self):
        if getattr(self, "_handle", None):
            try:
                _k32.CloseHandle(self._handle)
            except Exception:
                pass
            self._handle = None


def _shell_pid():
    hwnd = _u32.GetShellWindow()
    if not hwnd:
        return 0
    pid = wintypes.DWORD()
    _u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return int(pid.value)


def _env_block(env):
    if env is None:
        return None
    items = sorted(f"{k}={v}" for k, v in env.items())
    return ctypes.create_unicode_buffer("\0".join(items) + "\0\0")


def _spawn_reparented(args, env, creationflags, cwd):
    """CreateProcess with the shell as parent. Returns (hProcess, pid, read_fd)."""
    parent_pid = _shell_pid()
    if not parent_pid or parent_pid == os.getpid():
        raise OSError("no shell process to start from")
    parent = _k32.OpenProcess(PROCESS_CREATE_PROCESS | PROCESS_DUP_HANDLE, False, parent_pid)
    if not parent:
        raise ctypes.WinError(ctypes.get_last_error())
    me = _k32.GetCurrentProcess()
    ours = []      # handles in this process to close
    theirs = []    # handles placed in the shell process, closed there afterwards
    read_end = wintypes.HANDLE()
    attr_buf = None
    try:
        write_end = wintypes.HANDLE()
        if not _k32.CreatePipe(ctypes.byref(read_end), ctypes.byref(write_end), None, 0):
            raise ctypes.WinError(ctypes.get_last_error())
        ours.append(write_end.value)
        null = _k32.CreateFileW("NUL", GENERIC_READ | GENERIC_WRITE, FILE_SHARE_READ_WRITE, None,
                                OPEN_EXISTING, 0, None)
        if not null or null == INVALID_HANDLE_VALUE:
            raise ctypes.WinError(ctypes.get_last_error())
        ours.append(null)

        def give(handle):
            remote = wintypes.HANDLE()
            if not _k32.DuplicateHandle(me, handle, parent, ctypes.byref(remote), 0, True,
                                        DUPLICATE_SAME_ACCESS):
                raise ctypes.WinError(ctypes.get_last_error())
            theirs.append(remote.value)
            return remote.value

        remote_out = give(write_end.value)
        remote_in = give(null)

        size = ctypes.c_size_t()
        _k32.InitializeProcThreadAttributeList(None, 2, 0, ctypes.byref(size))
        attr_buf = ctypes.create_string_buffer(size.value)
        if not _k32.InitializeProcThreadAttributeList(attr_buf, 2, 0, ctypes.byref(size)):
            attr_buf = None
            raise ctypes.WinError(ctypes.get_last_error())
        parent_value = wintypes.HANDLE(parent)
        handle_list = (wintypes.HANDLE * 2)(remote_out, remote_in)
        if not _k32.UpdateProcThreadAttribute(attr_buf, 0, PROC_THREAD_ATTRIBUTE_PARENT_PROCESS,
                                              ctypes.byref(parent_value), ctypes.sizeof(parent_value),
                                              None, None):
            raise ctypes.WinError(ctypes.get_last_error())
        if not _k32.UpdateProcThreadAttribute(attr_buf, 0, PROC_THREAD_ATTRIBUTE_HANDLE_LIST,
                                              handle_list, ctypes.sizeof(handle_list), None, None):
            raise ctypes.WinError(ctypes.get_last_error())

        info = STARTUPINFOEXW()
        info.StartupInfo.cb = ctypes.sizeof(STARTUPINFOEXW)
        info.StartupInfo.dwFlags = STARTF_USESTDHANDLES
        info.StartupInfo.hStdInput = remote_in
        info.StartupInfo.hStdOutput = remote_out
        info.StartupInfo.hStdError = remote_out
        info.lpAttributeList = ctypes.cast(attr_buf, ctypes.c_void_p)
        process_info = PROCESS_INFORMATION()
        command_line = ctypes.create_unicode_buffer(subprocess.list2cmdline([str(a) for a in args]))
        flags = creationflags | EXTENDED_STARTUPINFO_PRESENT | CREATE_UNICODE_ENVIRONMENT
        if not _k32.CreateProcessW(None, command_line, None, None, True, flags, _env_block(env),
                                   cwd or os.getcwd(), ctypes.byref(info), ctypes.byref(process_info)):
            raise ctypes.WinError(ctypes.get_last_error())
        _k32.CloseHandle(process_info.hThread)
        read_fd = msvcrt.open_osfhandle(read_end.value, os.O_RDONLY)
        read_end = wintypes.HANDLE()  # now owned by read_fd
        return process_info.hProcess, int(process_info.dwProcessId), read_fd
    finally:
        if attr_buf is not None:
            _k32.DeleteProcThreadAttributeList(attr_buf)
        for remote in theirs:
            _k32.DuplicateHandle(parent, remote, None, None, 0, False, DUPLICATE_CLOSE_SOURCE)
        for handle in ours:
            _k32.CloseHandle(handle)
        if read_end.value:
            _k32.CloseHandle(read_end.value)
        _k32.CloseHandle(parent)


def popen_outside_tree(args, stdin=None, stdout=None, stderr=None, text=False, encoding=None, errors=None,
                       env=None, shell=False, creationflags=0, cwd=None, fallback=subprocess.Popen,
                       spawn=None):
    """``subprocess.Popen`` look-alike whose process is not our child.

    Supports what scrcpy needs: stdin=DEVNULL, stdout=PIPE, stderr=STDOUT.
    Anything else, or any failure, uses ``fallback`` (a normal child)."""
    kwargs = dict(stdin=stdin, stdout=stdout, stderr=stderr, text=text, encoding=encoding, errors=errors,
                  env=env, shell=shell, creationflags=creationflags, cwd=cwd)
    supported = (os.name == "nt" and not shell and stdin in (None, subprocess.DEVNULL)
                 and stdout == subprocess.PIPE and stderr == subprocess.STDOUT)
    if spawn is None and supported:
        spawn = _spawn_reparented
    if spawn is None:
        return fallback(args, **kwargs)
    try:
        handle, pid, read_fd = spawn(args, env, creationflags, cwd)
    except OSError:
        return fallback(args, **kwargs)
    if text or encoding or errors:
        stream = io.open(read_fd, "r", encoding=encoding or "utf-8", errors=errors or "strict")
    else:
        stream = io.open(read_fd, "rb")
    return DetachedProcess(args, handle, pid, stream)
