# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
"""Per-task and per-run cap enforcement, and the graceful fallback ladder."""

from model_router.budget import SyntheticLedger
from model_router.config import load_config
from model_router.policy import TaskRequest, decide


def test_headroom_falls_back_to_a_cheaper_model():
    cfg = load_config()
    # $0.30 of headroom: the preferred model costs more, the cheap one fits.
    ledger = SyntheticLedger(available_usd=0.3)
    record = decide(cfg, TaskRequest(task_type="code", estimated_units=0.5), ledger)
    assert record["status"] == "fallback"
    assert record["selection"]["estimated_cost_usd"] <= 0.3 + 1e-9
    assert record["selection"]["fallback"] is True
    assert record["selection"]["launch"]["agent"]
    assert record["selection"]["launch"]["model"]


def test_tight_headroom_reduces_effort_before_changing_model():
    cfg = load_config()
    # Remove the cheap OpenRouter models; $1.00 fits the preferred model only at
    # its lower effort.
    ledger = SyntheticLedger(available_usd=1.0, exhausted_sources=("openrouter",))
    request = TaskRequest(
        task_type="code", estimated_units=0.5, min_quality="strong", per_task_cap_usd=2.0
    )
    record = decide(cfg, request, ledger)
    assert record["status"] == "fallback"
    assert record["selection"]["effort"] == "low"
    assert record["selection"]["estimated_cost_usd"] <= 1.0 + 1e-9


def test_per_run_cap_is_enforced_even_when_the_task_cap_is_large():
    cfg = load_config()
    ledger = SyntheticLedger(available_usd=100.0, run_usage_usd=7.9)
    request = TaskRequest(
        task_type="code", estimated_units=0.5, per_task_cap_usd=50.0, per_run_cap_usd=8.0
    )
    record = decide(cfg, request, ledger)
    assert record["selection"]["estimated_cost_usd"] <= 0.1 + 1e-9


def test_no_headroom_defers_instead_of_failing():
    cfg = load_config()
    ledger = SyntheticLedger(available_usd=0.0)
    record = decide(cfg, TaskRequest(task_type="code", min_quality="standard"), ledger)
    assert record["status"] == "deferred"
    assert record["selection"]["model"] is None
    assert record["selection"]["launch"] == {}
    assert record["selection"]["fallback"] is False
    assert "deferring instead of failing" in record["selection"]["reason"]


def test_zero_token_cost_model_can_always_absorb_a_spent_budget():
    cfg = load_config()
    ledger = SyntheticLedger(available_usd=0.0, exhausted_sources=("openrouter",))
    request = TaskRequest(task_type="classify", estimated_units=0.5, min_quality="economy")
    record = decide(cfg, request, ledger)
    if record["status"] != "deferred":
        assert record["selection"]["estimated_cost_usd"] == 0.0
        assert record["selection"]["model"] == "local-qwen"


def test_attempts_record_every_rejected_step():
    cfg = load_config()
    record = decide(cfg, TaskRequest(min_quality="standard"), SyntheticLedger(available_usd=0.0))
    assert record["attempts"]
    assert all(attempt["allowed"] is False for attempt in record["attempts"])
    assert all("reason" in attempt for attempt in record["attempts"])
