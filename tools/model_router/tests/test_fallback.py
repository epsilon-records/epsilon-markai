# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
"""Fallback: quota and balance exhaustion degrade, they never fail a task."""

from model_router.budget import EnvLedger, SyntheticLedger
from model_router.config import load_config
from model_router.policy import TaskRequest, decide

VALID = {"selected", "fallback", "deferred"}


def test_quota_exhaustion_falls_back_to_another_provider():
    cfg = load_config()
    ledger = SyntheticLedger(available_usd=100.0, exhausted_sources=("openrouter",))
    record = decide(cfg, TaskRequest(task_type="code"), ledger)
    assert record["status"] in {"selected", "fallback"}
    assert record["selection"]["provider"] != "deepseek"
    assert record["selection"]["provider"] != "gemini"
    assert record["policy"]["quota"]["openrouter"]["exhausted"] is True


def test_balance_exhaustion_with_a_free_model_still_serves_the_task():
    cfg = load_config()
    ledger = SyntheticLedger(available_usd=0.0, exhausted_sources=("openrouter",))
    request = TaskRequest(task_type="classify", estimated_units=0.5, min_quality="economy")
    record = decide(cfg, request, ledger)
    assert record["status"] == "fallback"
    assert record["selection"]["model"] == "local-qwen"
    assert record["selection"]["estimated_cost_usd"] == 0.0


def test_a_near_limit_openrouter_balance_falls_back_before_failure(monkeypatch):
    cfg = load_config()
    monkeypatch.setenv("OPENROUTER_BALANCE_USD", "0.42")
    variables = {
        "openrouter": {
            "exhausted_env": "OPENROUTER_QUOTA_EXHAUSTED",
            "balance_env": "OPENROUTER_BALANCE_USD",
            "floor_usd": 0.5,
        }
    }
    record = decide(
        cfg,
        TaskRequest(task_type="code"),
        EnvLedger(available_usd=100.0, quota_variables=variables),
    )
    assert record["policy"]["quota"]["openrouter"]["exhausted"] is True
    assert record["status"] in {"selected", "fallback"}
    assert record["selection"]["provider"] not in {"deepseek", "gemini"}


def test_a_spent_ledger_never_raises_and_always_decides():
    cfg = load_config()
    states = [
        SyntheticLedger(available_usd=0.0),
        SyntheticLedger(available_usd=0.0, run_usage_usd=99.0),
        SyntheticLedger(available_usd=1e-9, exhausted_sources=("openrouter",)),
    ]
    for ledger in states:
        record = decide(cfg, TaskRequest(task_type="code"), ledger)
        assert record["status"] in VALID
