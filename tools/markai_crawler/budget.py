# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
"""Ceilings on AI use, checked before a request is sent."""

import time


class LimitReached(RuntimeError):
    def __init__(self, scope, name):
        super().__init__(f"{scope} limit reached: {name}")
        self.scope = scope
        self.name = name


class Budget:
    """Usage against one set of limits. A parent budget is charged as well.

    The worst case is reserved before each request. If the outcome is unknown,
    for example after a timeout, the reservation stays charged.
    """

    def __init__(self, limits, scope, parent=None, clock=time.monotonic):
        self.limits, self.scope, self.parent = limits, scope, parent
        self._clock = clock
        self._start = clock()
        self.calls = self.tokens = self.passes = 0
        self.usd = 0.0

    def _chain(self):
        # Outermost first, so an exhausted run is not blamed on the repository.
        return [*(self.parent._chain() if self.parent else []), self]

    def seconds_left(self):
        return min(b.limits.seconds - (b._clock() - b._start) for b in self._chain())

    def tokens_left(self):
        return min(b.limits.tokens - b.tokens for b in self._chain())

    def check_time(self):
        for budget in self._chain():
            if budget.limits.seconds <= budget._clock() - budget._start:
                raise LimitReached(budget.scope, "seconds")

    def start_pass(self):
        self.check_time()
        for budget in self._chain():
            if budget.passes >= budget.limits.passes:
                raise LimitReached(budget.scope, "passes")
        for budget in self._chain():
            budget.passes += 1

    def reserve(self, tokens, usd):
        self.check_time()
        for budget in self._chain():
            if budget.calls + 1 > budget.limits.calls:
                raise LimitReached(budget.scope, "calls")
            if budget.tokens + tokens > budget.limits.tokens:
                raise LimitReached(budget.scope, "tokens")
            if budget.usd + usd > budget.limits.usd:
                raise LimitReached(budget.scope, "usd")
        for budget in self._chain():
            budget.calls += 1
            budget.tokens += tokens
            budget.usd += usd
        return tokens, usd

    def settle(self, reservation, tokens, usd):
        """Replace a reservation with what the request really used."""
        for budget in self._chain():
            budget.tokens += tokens - reservation[0]
            budget.usd += usd - reservation[1]

    def usage(self):
        return {
            "calls": self.calls,
            "tokens": self.tokens,
            "usd": round(self.usd, 6),
            "passes": self.passes,
            "seconds": round(self._clock() - self._start, 3),
        }
