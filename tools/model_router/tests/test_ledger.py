# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
"""The one narrow budget interface and its three shipped implementations."""

import pytest

from model_router.budget import EnvLedger, StubLedger, SyntheticLedger, build_ledger
from model_router.config import load_config


def test_stub_is_optimistic_and_enforces_nothing():
    ledger = StubLedger()
    balance = ledger.get_balance()
    assert balance.available_usd > 0
    check = ledger.check_cap(
        run_id="r",
        task_id="t",
        per_task_cap_usd=1.0,
        per_run_cap_usd=2.0,
        estimated_cost_usd=99.0,
    )
    assert check.allowed is True
    assert ledger.get_quota("openrouter").exhausted is False
    assert ledger.get_usage(run_id="r", task_id="t").run_id == "r"


def test_synthetic_check_cap_math():
    ledger = SyntheticLedger(available_usd=1.0, run_usage_usd=7.0, task_usage_usd=0.5)
    check = ledger.check_cap(
        run_id="r",
        task_id="t",
        per_task_cap_usd=2.0,
        per_run_cap_usd=8.0,
        estimated_cost_usd=0.4,
    )
    assert check.run_remaining_usd == 1.0
    assert check.task_remaining_usd == 1.5
    assert check.allowed is True
    too_big = ledger.check_cap(
        run_id="r",
        task_id="t",
        per_task_cap_usd=2.0,
        per_run_cap_usd=8.0,
        estimated_cost_usd=1.5,
    )
    assert too_big.allowed is False


def test_synthetic_quota_state():
    ledger = SyntheticLedger(exhausted_sources=("openrouter",))
    assert ledger.get_quota("openrouter").exhausted is True
    assert ledger.get_quota("anthropic").exhausted is False


def test_env_ledger_reads_the_named_exhaustion_flag(monkeypatch):
    monkeypatch.setenv("OPENROUTER_QUOTA_EXHAUSTED", "true")
    ledger = EnvLedger(
        quota_variables={"openrouter": {"exhausted_env": "OPENROUTER_QUOTA_EXHAUSTED"}}
    )
    state = ledger.get_quota("openrouter")
    assert state.exhausted is True
    assert "set" in state.detail
    monkeypatch.delenv("OPENROUTER_QUOTA_EXHAUSTED")
    assert ledger.get_quota("openrouter").exhausted is False


def test_env_ledger_never_needs_a_key_value():
    config = load_config()
    ledger = build_ledger("env", config=config, available_usd=5.0)
    assert ledger.get_quota("openrouter").exhausted is False
    assert ledger.get_balance().available_usd == 5.0


def test_env_ledger_reads_the_published_balance_against_the_floor(monkeypatch):
    config = load_config()
    ledger = build_ledger("env", config=config)
    monkeypatch.setenv("OPENROUTER_BALANCE_USD", "0.42")
    state = ledger.get_quota("openrouter")
    assert state.exhausted is True
    assert state.remaining_units == pytest.approx(0.42)
    assert "floor" in state.detail
    monkeypatch.setenv("OPENROUTER_BALANCE_USD", "12.0")
    assert ledger.get_quota("openrouter").exhausted is False


def test_synthetic_quota_balance_below_floor_is_exhausted():
    ledger = SyntheticLedger(quota_remaining_usd={"openrouter": 0.2}, quota_floor_usd=0.5)
    state = ledger.get_quota("openrouter")
    assert state.exhausted is True
    assert state.remaining_units == pytest.approx(0.2)
    assert ledger.get_quota("anthropic").exhausted is False


def test_build_ledger_rejects_an_unknown_name():
    with pytest.raises(ValueError, match="unknown ledger"):
        build_ledger("mystery")
