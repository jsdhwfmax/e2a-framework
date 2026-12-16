"""Per-turn ceilings, independent of transport retries, quotas and permits."""
from contextlib import contextmanager
from threading import Lock
from types import MappingProxyType

from .config import resolve_config
from .core import Deadline


class BudgetExceeded(PermissionError):
    pass


class TurnBudget:
    """Reserve worst-case usage before each call, including final synthesis.

    Failed and cancelled attempts remain charged. No admission lock spans I/O.
    Cost is in millionths of the application's billing currency.
    """
    def __init__(self, config=None, *, overrides=None, deadline=None):
        limits = {key: resolve_config('adaptive_' + key, config, overrides)
                  for key in ('model_calls', 'tool_calls', 'tokens', 'cost_micros',
                              'seconds', 'concurrency', 'depth', 'delegation_calls')}
        if any(type(n) is not int or n <= 0 for n in limits.values()):
            raise ValueError('positive integer limits required')
        self.limits = MappingProxyType(limits)
        seconds = limits['seconds']
        self.deadline = Deadline.after(seconds) if deadline is None or deadline.remaining() > seconds else deadline
        self._used = dict(model_calls=0, tool_calls=0, tokens=0, cost_micros=0, delegation_calls=0)
        self._lock = Lock()
        self._active = 0

    @property
    def used(self):
        with self._lock:
            return {key: value for key, value in self._used.items() if key != 'delegation_calls' or value}

    @contextmanager
    def reserve(self, kind, *, depth, tokens=0, cost_micros=None):
        if kind not in ('model', 'tool', 'delegation') or any(type(v) is not int or v < 0
                                                for v in (depth, tokens, cost_micros)):
            raise ValueError('explicit upper bounds required')
        if depth < 1 or (kind == 'model' and not tokens):
            raise ValueError('positive depth and model token reservation required')
        leaf = kind != 'delegation'
        charges = {kind + '_calls': 1, 'tokens': tokens, 'cost_micros': cost_micros}
        with self._lock:
            self.deadline.check('adaptive call')
            if (depth > self.limits['depth'] or (leaf and self._active >= self.limits['concurrency'])
                    or any(self._used[k] + v > self.limits[k] for k, v in charges.items())):
                raise BudgetExceeded('turn limit reached')
            for key, value in charges.items():
                self._used[key] += value
            self._active += int(leaf)
        try:
            yield self.deadline
        finally:
            with self._lock:
                self._active -= int(leaf)
