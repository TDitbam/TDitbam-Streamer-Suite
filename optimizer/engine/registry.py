import hashlib
from dataclasses import dataclass
from threading import RLock
from typing import Dict, Tuple, Optional
import psutil

STATE_NEW = "NEW"
STATE_STABLE = "STABLE"

@dataclass
class ProcessState:
    pid: int
    create_time: float
    exe_hash: str
    last_decision_id: Optional[Tuple] = None
    last_apply_ts: float = 0.0
    state: str = STATE_NEW
    original_affinity: Optional[Tuple[int, ...]] = None
    applied_affinity: Optional[Tuple[int, ...]] = None
    original_priority: Optional[int] = None
    applied_priority: Optional[int] = None

    @property
    def identity(self) -> Tuple:
        return (self.pid, self.create_time, self.exe_hash)

class ProcessRegistry:
    def __init__(self):
        self._entries: Dict[Tuple, ProcessState] = {}
        self.lock = RLock()
        self.management_enabled = True

    def _get_exe_hash(self, exe_path: str) -> str:
        return hashlib.sha256(exe_path.lower().encode()).hexdigest()

    def update_or_create(self, pid: int, create_time: float, exe_path: str) -> ProcessState:
        exe_hash = self._get_exe_hash(exe_path)
        key = (pid, create_time, exe_hash)
        if key not in self._entries:
            self._entries[key] = ProcessState(pid, create_time, exe_hash)
        return self._entries[key]

    def invalidate_decisions(self):
        for state in self._entries.values():
            state.last_decision_id = None
            state.last_apply_ts = 0.0

    def release_inactive(self, active_keys):
        """Restore settings still owned by this session. Retain failed entries for retry."""
        removed = []
        pending = []
        for key, state in list(self._entries.items()):
            if key in active_keys:
                continue
            try:
                if state.applied_affinity is not None or state.applied_priority is not None:
                    proc = psutil.Process(state.pid)
                    if proc.create_time() == state.create_time:
                        if state.applied_affinity is not None:
                            if set(proc.cpu_affinity()) == set(state.applied_affinity):
                                proc.cpu_affinity(list(state.original_affinity))
                            state.applied_affinity = state.original_affinity = None
                        if state.applied_priority is not None:
                            if proc.nice() == state.applied_priority:
                                proc.nice(state.original_priority)
                            state.applied_priority = state.original_priority = None
            except psutil.NoSuchProcess:
                pass
            except (psutil.AccessDenied, OSError, ValueError):
                pending.append(state.pid)
                continue
            del self._entries[key]
            removed.append(key)
        return removed, pending

    def get_entry_key(self, pid: int, create_time: float, exe_path: str) -> Tuple:
        return (pid, create_time, self._get_exe_hash(exe_path))

    def remove_stale(self, active_keys):
        removed, _ = self.release_inactive(active_keys)
        return removed
