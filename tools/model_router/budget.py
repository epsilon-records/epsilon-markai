# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
"""The one narrow budget interface, and the ledgers that implement it.

Items 741 (unified USD balance) and 742 (USD spending dashboard) own the
ledger. Until they publish an API, this module defines the single interface the
router needs and ships stand-ins:

* :class:`StubLedger` answers optimistically and refuses nothing. It is the
  default, so a missing ledger never blocks a task.
* :class:`SyntheticLedger` is the fixture the demo and the tests drive. It
  proves the cap, the balance and an exhausted quota all fire.
* :class:`EnvLedger` reads a published balance or exhaustion flag from named
  environment variables. It pulls OpenRouter exhaustion from wherever it is
  tracked, so a fallback fires before the provider refuses a task.

The interface is three reads and one check:

    get_balance()            the unified USD balance (item 741)
    get_usage(run_id, task_id)  spend so far (item 742)
    check_cap(...)           whether an estimated cost fits both caps
    get_quota(source)        whether a provider quota is exhausted
"""

import os
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class Balance:
    """The unified prepaid USD balance (item 741)."""

    available_usd: float
    source: str
    detail: str = ""


@dataclass(frozen=True)
class Usage:
    """Spend recorded by the dashboard (item 742)."""

    run_usd: float = 0.0
    task_usd: float = 0.0
    run_id: str = ""
    task_id: str = ""
    detail: str = ""


@dataclass(frozen=True)
class CapCheck:
    """Whether one estimated cost fits the run and task caps."""

    allowed: bool
    run_remaining_usd: float
    task_remaining_usd: float
    reason: str = ""


@dataclass(frozen=True)
class QuotaState:
    """Whether a provider quota (for example OpenRouter) is exhausted."""

    source: str
    exhausted: bool
    remaining_units: float | None = None
    resets_at: str = ""
    detail: str = ""


class BudgetLedger(Protocol):
    """The only budget surface the router depends on."""

    name: str

    def get_balance(self) -> Balance: ...

    def get_usage(self, run_id: str = "", task_id: str = "") -> Usage: ...

    def check_cap(
        self,
        *,
        run_id: str,
        task_id: str,
        per_task_cap_usd: float,
        per_run_cap_usd: float,
        estimated_cost_usd: float,
    ) -> CapCheck: ...

    def get_quota(self, source: str) -> QuotaState: ...


# A finite sentinel, so a decision record stays strict, valid JSON. The stub
# treats it as unbounded.
UNBOUNDED_USD = 1_000_000_000.0


class StubLedger:
    """The ledger stand-in until items 741 and 742 publish their API.

    It enforces no cap: it answers allowed, with the full requested headroom,
    and never reports an exhausted quota. A decision still records the check
    and its inputs, so swapping in the real client changes no router code.
    """

    name = "stub"

    def get_balance(self) -> Balance:
        return Balance(
            available_usd=UNBOUNDED_USD,
            source="stub",
            detail="item 741 unified USD balance is not published yet; the stub is unbounded",
        )

    def get_usage(self, run_id: str = "", task_id: str = "") -> Usage:
        return Usage(
            run_id=run_id,
            task_id=task_id,
            detail="item 742 spending dashboard is not published yet",
        )

    def check_cap(
        self,
        *,
        run_id: str,
        task_id: str,
        per_task_cap_usd: float,
        per_run_cap_usd: float,
        estimated_cost_usd: float,
    ) -> CapCheck:
        return CapCheck(
            allowed=True,
            run_remaining_usd=per_run_cap_usd,
            task_remaining_usd=per_task_cap_usd,
            reason="stub ledger: the cap is recorded but not enforced",
        )

    def get_quota(self, source: str) -> QuotaState:
        return QuotaState(source=source, exhausted=False, detail="stub ledger: quota unchecked")


class SyntheticLedger:
    """An in-memory ledger for the demo, the tests and a dry run.

    ``available_usd`` is the item 741 balance. ``run_usage_usd`` and
    ``task_usage_usd`` are item 742 spend already recorded. ``exhausted_sources``
    is the set of provider quota sources that are spent.
    """

    name = "synthetic"

    def __init__(
        self,
        available_usd: float = 100.0,
        run_usage_usd: float = 0.0,
        task_usage_usd: float = 0.0,
        exhausted_sources=(),
        quota_remaining_usd=None,
        quota_floor_usd: float = 0.0,
        detail: str = "",
    ):
        self.available_usd = float(available_usd)
        self.run_usage_usd = float(run_usage_usd)
        self.task_usage_usd = float(task_usage_usd)
        self.exhausted_sources = {str(source) for source in exhausted_sources}
        self.quota_remaining_usd = {
            str(source): float(value) for source, value in (quota_remaining_usd or {}).items()
        }
        self.quota_floor_usd = float(quota_floor_usd)
        self.detail = detail

    def get_balance(self) -> Balance:
        return Balance(available_usd=self.available_usd, source=self.name, detail=self.detail)

    def get_usage(self, run_id: str = "", task_id: str = "") -> Usage:
        return Usage(
            run_usd=self.run_usage_usd,
            task_usd=self.task_usage_usd,
            run_id=run_id,
            task_id=task_id,
        )

    def check_cap(
        self,
        *,
        run_id: str,
        task_id: str,
        per_task_cap_usd: float,
        per_run_cap_usd: float,
        estimated_cost_usd: float,
    ) -> CapCheck:
        run_remaining = per_run_cap_usd - self.run_usage_usd
        task_remaining = per_task_cap_usd - self.task_usage_usd
        headroom = min(run_remaining, task_remaining, self.available_usd)
        allowed = estimated_cost_usd <= headroom + 1e-9
        headroom_text = f"${headroom:.4f} of remaining headroom"
        reason = (
            f"estimated ${estimated_cost_usd:.4f} fits {headroom_text}"
            if allowed
            else f"estimated ${estimated_cost_usd:.4f} exceeds {headroom_text}"
        )
        return CapCheck(
            allowed=allowed,
            run_remaining_usd=max(run_remaining, 0.0),
            task_remaining_usd=max(task_remaining, 0.0),
            reason=reason,
        )

    def get_quota(self, source: str) -> QuotaState:
        remaining = self.quota_remaining_usd.get(source)
        spent = source in self.exhausted_sources
        near_floor = remaining is not None and remaining <= self.quota_floor_usd
        exhausted = spent or near_floor
        if near_floor:
            detail = (
                f"synthetic balance ${remaining:.4f} at or below floor ${self.quota_floor_usd:.4f}"
            )
        elif spent:
            detail = "synthetic quota exhausted"
        else:
            detail = "synthetic quota available"
        return QuotaState(
            source=source,
            exhausted=exhausted,
            remaining_units=remaining,
            detail=detail,
        )


class EnvLedger:
    """A read-only ledger backed by named environment variables.

    The names come from the config's quota sources. A truthy exhaustion flag
    (or a non-positive credit balance) marks the quota spent. Only the flag is
    read; a key value is never loaded, recorded or logged.
    """

    name = "env"

    def __init__(
        self,
        available_usd: float = 100.0,
        run_usage_usd: float = 0.0,
        task_usage_usd: float = 0.0,
        quota_variables=None,
    ):
        self.available_usd = float(available_usd)
        self.run_usage_usd = float(run_usage_usd)
        self.task_usage_usd = float(task_usage_usd)
        self.quota_variables = dict(quota_variables or {})

    def get_balance(self) -> Balance:
        return Balance(available_usd=self.available_usd, source=self.name)

    def get_usage(self, run_id: str = "", task_id: str = "") -> Usage:
        return Usage(
            run_usd=self.run_usage_usd,
            task_usd=self.task_usage_usd,
            run_id=run_id,
            task_id=task_id,
        )

    def check_cap(
        self,
        *,
        run_id: str,
        task_id: str,
        per_task_cap_usd: float,
        per_run_cap_usd: float,
        estimated_cost_usd: float,
    ) -> CapCheck:
        run_remaining = per_run_cap_usd - self.run_usage_usd
        task_remaining = per_task_cap_usd - self.task_usage_usd
        headroom = min(run_remaining, task_remaining, self.available_usd)
        allowed = estimated_cost_usd <= headroom + 1e-9
        return CapCheck(
            allowed=allowed,
            run_remaining_usd=max(run_remaining, 0.0),
            task_remaining_usd=max(task_remaining, 0.0),
            reason=f"estimated ${estimated_cost_usd:.4f} against ${headroom:.4f} of headroom",
        )

    def get_quota(self, source: str) -> QuotaState:
        """Read the exhaustion flag and the published balance for one source.

        A truthy exhaustion flag (or a balance at or below its configured floor)
        marks the provider spent, so the router falls back before OpenRouter
        refuses the task. Only the flag and the balance number are read; a key
        value is never loaded, recorded or logged.
        """
        variables = self.quota_variables.get(source, {})
        flag_variable = variables.get("exhausted_env", "")
        balance_variable = variables.get("balance_env", "")
        floor = float(variables.get("floor_usd", 0.0))
        flagged = False
        if flag_variable:
            try:
                raw = os.environ.get(flag_variable, "")
            except OSError:  # pragma: no cover - a broken environment is a real error.
                raw = ""
            flagged = raw.strip().lower() in {"1", "true", "yes", "exhausted", "spent"}
        remaining = None
        parsed = False
        if balance_variable:
            try:
                raw_balance = os.environ.get(balance_variable, "")
                remaining = float(raw_balance)
                parsed = True
            except (OSError, ValueError):
                remaining = None
        near_floor = parsed and remaining <= floor
        exhausted = flagged or near_floor
        if near_floor:
            detail = f"{balance_variable}=${remaining:.4f} at or below floor ${floor:.4f}"
        elif flagged:
            detail = f"{flag_variable}=set"
        elif parsed:
            detail = f"{balance_variable}=${remaining:.4f} above floor"
        else:
            detail = "no published quota state; assumed available"
        return QuotaState(
            source=source,
            exhausted=exhausted,
            remaining_units=remaining,
            detail=detail,
        )


def build_ledger(name, config=None, **kwargs):
    """Build a ledger by name. ``env`` wires the config's quota variables."""
    if name == "stub":
        return StubLedger()
    if name == "synthetic":
        return SyntheticLedger(**kwargs)
    if name == "env":
        quota_variables = {
            source.name: {
                "exhausted_env": source.exhausted_env,
                "balance_env": source.balance_env,
                "floor_usd": source.floor_usd,
            }
            for source in (config.quota_sources if config else ())
        }
        return EnvLedger(quota_variables=quota_variables, **kwargs)
    raise ValueError(f"unknown ledger: {name}")
