# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
"""The whole loop on a synthetic ledger: decide, store, then report.

No network, no credentials and no real ledger. The first scenario has headroom;
the second has the run budget nearly spent and the OpenRouter quota exhausted.
The second decision must fall back and stay within budget rather than fail.
"""

from model_router.budget import SyntheticLedger
from model_router.config import load_config
from model_router.decisions import RouterStore, build_record
from model_router.metrics import summarize
from model_router.policy import TaskRequest, decide


def test_under_budget_then_nearly_exhausted(tmp_path):
    cfg = load_config()
    store = RouterStore(tmp_path)
    request = TaskRequest(
        task_type="code",
        estimated_units=0.5,
        min_quality="standard",
        run_id="run-1",
        task_id="task-1",
    )

    healthy = build_record(decide(cfg, request, SyntheticLedger(available_usd=25.0)), "synthetic")
    tight = build_record(
        decide(
            cfg,
            request,
            SyntheticLedger(
                available_usd=0.45,
                run_usage_usd=7.5,
                task_usage_usd=0.9,
                exhausted_sources=("openrouter",),
            ),
        ),
        "synthetic",
    )
    store.append_decision(healthy)
    store.append_decision(tight)

    assert healthy["status"] == "selected"
    assert tight["status"] == "fallback"
    assert tight["selection"]["fallback"] is True
    assert tight["selection"]["estimated_cost_usd"] <= 0.45 + 1e-9
    assert tight["selection"]["estimated_cost_usd"] < healthy["selection"]["estimated_cost_usd"]
    assert tight["selection"]["launch"]["model"]

    summary = summarize(store.decisions(), quality_rank=cfg.policy.quality_rank)
    store.append_metrics(summary)

    assert len(store.decisions()) == 2
    assert len(store.metrics()) == 1
    assert summary["totals"]["selected"] == 1
    assert summary["totals"]["fallbacks"] == 1
    assert summary["totals"]["deferred"] == 0
    assert summary["runs"]["run-1"]["decisions"] == 2


def test_deferred_task_is_still_a_record(tmp_path):
    cfg = load_config()
    store = RouterStore(tmp_path)
    record = build_record(
        decide(cfg, TaskRequest(min_quality="standard"), SyntheticLedger(available_usd=0.0)),
        "synthetic",
    )
    store.append_decision(record)
    assert record["status"] == "deferred"
    assert store.decisions()[0]["schema"] == 1
