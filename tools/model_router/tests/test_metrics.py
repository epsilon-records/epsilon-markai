# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
"""The owner metrics summary: cost and quality per run and per task."""

from model_router.budget import SyntheticLedger
from model_router.config import load_config
from model_router.decisions import build_record
from model_router.metrics import summarize
from model_router.policy import TaskRequest, decide


def records():
    cfg = load_config()
    request = TaskRequest(task_type="code", run_id="run-1", task_id="task-a")
    first = build_record(decide(cfg, request, SyntheticLedger(available_usd=25.0)), "synthetic")
    second = build_record(decide(cfg, request, SyntheticLedger(available_usd=0.3)), "synthetic")
    other = build_record(
        decide(
            cfg,
            TaskRequest(task_type="code", run_id="run-1", task_id="task-b", min_quality="frontier"),
            SyntheticLedger(available_usd=25.0),
        ),
        "synthetic",
    )
    return cfg, [first, second, other]


def test_summary_counts_statuses_and_cost():
    cfg, rows = records()
    summary = summarize(rows, quality_rank=cfg.policy.quality_rank)
    assert summary["decisions"] == 3
    assert summary["totals"]["fallbacks"] >= 1
    assert summary["totals"]["estimated_cost_usd"] == round(
        sum(row["selection"]["estimated_cost_usd"] for row in rows), 6
    )


def test_summary_is_grouped_by_run_and_task():
    cfg, rows = records()
    summary = summarize(rows, quality_rank=cfg.policy.quality_rank)
    assert set(summary["runs"]) == {"run-1"}
    assert set(summary["tasks"]) == {"task-a", "task-b"}
    assert summary["runs"]["run-1"]["decisions"] == 3
    assert summary["tasks"]["task-a"]["decisions"] == 2


def test_quality_is_reported_as_a_distribution():
    cfg, rows = records()
    summary = summarize(rows, quality_rank=cfg.policy.quality_rank)
    assert summary["totals"]["quality"]
    assert summary["totals"]["average_quality_rank"] is not None


def test_empty_log_summarizes_to_zero():
    summary = summarize([], quality_rank=load_config().policy.quality_rank)
    assert summary["decisions"] == 0
    assert summary["totals"]["estimated_cost_usd"] == 0.0
    assert summary["totals"]["average_quality_rank"] is None
