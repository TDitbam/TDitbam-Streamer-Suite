import psutil
import time
from typing import List
from ..policy.models import Decision, PolicyType, CorePool
from .registry import ProcessState
from .cache import ProcessStateCache

class Enforcer:
    def __init__(self, cache: ProcessStateCache, core_pool: CorePool, cooldown_ms: int = 500):
        self.cache = cache
        self.core_pool = core_pool
        self.cooldown_s = cooldown_ms / 1000.0

    def enforce(self, proc: psutil.Process, state: ProcessState, decision: Decision, affinity=None, affinity_enabled=True) -> bool:
        now = time.time()
        
        # Mapping intent to hardware
        cores, priority = self._map_decision_to_hardware(decision)
        
        if not affinity_enabled:
            cores = []
        elif affinity is not None:
            cores = list(affinity)
        decision_id = (*decision.get_stable_id(), tuple(cores), affinity_enabled)

        # Idempotency check: hash match + cooldown
        if state.last_decision_id == decision_id:
            return False
            
        if (now - state.last_apply_ts) < self.cooldown_s:
            return False

        try:
            restored = False
            if not affinity_enabled and state.applied_affinity is not None:
                if set(proc.cpu_affinity()) == set(state.applied_affinity):
                    proc.cpu_affinity(list(state.original_affinity))
                    restored = True
                state.original_affinity = None
                state.applied_affinity = None

            changed = self.cache.needs_update(state.identity, cores, priority) or state.last_decision_id is None
            if changed:
                if cores:
                    current = tuple(proc.cpu_affinity())
                    original = (state.original_affinity if state.applied_affinity is not None
                                and set(current) == set(state.applied_affinity) else current)
                    proc.cpu_affinity(cores)
                    state.original_affinity = original
                    state.applied_affinity = tuple(cores)
                current_priority = proc.nice()
                original_priority = (state.original_priority if current_priority == state.applied_priority
                                     and state.applied_priority is not None else current_priority)
                proc.nice(priority)
                state.original_priority = original_priority
                state.applied_priority = priority
            state.last_apply_ts = now
            state.last_decision_id = decision_id
            return changed or restored
        except (psutil.AccessDenied, psutil.ZombieProcess, psutil.NoSuchProcess, OSError):
            self.cache.remove(state.identity)
            return False
        return False

    def _map_decision_to_hardware(self, decision: Decision):
        if decision.policy_type == PolicyType.P_CORE:
            cores = self.core_pool.performance_cores
        elif decision.policy_type == PolicyType.E_CORE:
            cores = self.core_pool.efficiency_cores
        else:
            cores = list(range(psutil.cpu_count()))
            
        if decision.priority > 0:
            priority = psutil.HIGH_PRIORITY_CLASS
        elif decision.priority < 0:
            priority = psutil.BELOW_NORMAL_PRIORITY_CLASS
        else:
            priority = psutil.NORMAL_PRIORITY_CLASS
            
        return cores, priority
