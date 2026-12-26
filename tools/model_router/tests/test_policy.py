# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
"""The selection policy: transparent inputs, filters and the documented score."""

from model_router.budget import StubLedger, SyntheticLedger
from model_router.config import load_config
from model_router.policy import TaskRequest, decide, estimate_cost, evaluate_candidates


def test_score_matches_the_documented_formula():
    cfg = load_config()
    evaluations, context = evaluate_candidates(cfg, TaskRequest(task_type="code"), StubLedger())
    weights = context["weights"]
    for item in evaluations:
        expected = (
            weights["quality"] * item.quality_norm
            + weights["latency"] * item.latency_norm
            - weights["cost"] * item.cost_norm
            + item.task_bonus
        )
        assert abs(item.score - expected) < 1e-5


def test_every_input_is_stored_beside_the_decision():
    cfg = load_config()
    record = decide(cfg, TaskRequest(), StubLedger())
    assert record["policy"]["weights"]["quality"] == cfg.policy.quality_weight
    assert record["policy"]["ranks"]["quality"] == cfg.policy.quality_rank
    table = record["candidates"][0]
    for key in ("score", "quality_norm", "latency_norm", "cost_norm", "task_bonus", "exclusions"):
        assert key in table


def test_quality_filter_excludes_lower_classes():
    cfg = load_config()
    evaluations, _ = evaluate_candidates(cfg, TaskRequest(min_quality="frontier"), StubLedger())
    eligible = [item for item in evaluations if item.eligible]
    assert eligible
    assert all(item.quality_class == "frontier" for item in eligible)
    excluded = [item for item in evaluations if not item.eligible]
    assert all("below required frontier" in item.exclusions[0] for item in excluded)


def test_latency_filter_accepts_faster_classes():
    cfg = load_config()
    evaluations, _ = evaluate_candidates(cfg, TaskRequest(max_latency="fast"), StubLedger())
    eligible = [item for item in evaluations if item.eligible]
    assert eligible
    assert {item.latency_class for item in eligible} == {"fast"}


def test_exhausted_quota_removes_a_provider_before_selection():
    cfg = load_config()
    ledger = SyntheticLedger(exhausted_sources=("openrouter",))
    evaluations, context = evaluate_candidates(cfg, TaskRequest(), ledger)
    assert context["quota"]["openrouter"]["exhausted"] is True
    excluded = [item for item in evaluations if not item.eligible]
    assert excluded
    assert all(item.quota_source == "openrouter" for item in excluded)


def test_task_type_bonus_is_added_and_recorded():
    cfg = load_config()
    evaluations, _ = evaluate_candidates(cfg, TaskRequest(task_type="code"), StubLedger())
    codex = next(item for item in evaluations if item.name == "codex-sol")
    assert codex.task_bonus == 0.15
    assert codex.score > codex.quality_norm


def test_cost_estimate_uses_units_and_effort():
    cfg = load_config()
    model = next(item for item in cfg.models if item.name == "claude-sonnet")
    assert estimate_cost(cfg, model, 1.0, "medium") == 3.0
    assert estimate_cost(cfg, model, 1.0, "low") == 1.8


def test_ordering_is_deterministic_and_eligible_first():
    cfg = load_config()
    first, _ = evaluate_candidates(cfg, TaskRequest(), StubLedger())
    second, _ = evaluate_candidates(cfg, TaskRequest(), StubLedger())
    assert [item.name for item in first] == [item.name for item in second]
    eligible = [item.eligible for item in first]
    assert eligible == sorted(eligible, reverse=True)
