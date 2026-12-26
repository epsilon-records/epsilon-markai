# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
"""Category rules and the transparent score."""

from rsi.config import ScoreSettings
from rsi.events import Entry
from rsi.score import category_for, score_entries, score_entry


def entry(**changes):
    base = {
        "signature": "abc",
        "canonical": "github_actions;...",
        "source": "github_actions",
        "repo": "epsilon-records/epsilonkit",
        "workflow": "PR Checks",
        "job": "code quality",
        "step": "oxlint",
        "message": "do not use any type assertions",
        "count": 3,
    }
    return Entry(**{**base, **changes})


def test_category_rules():
    assert category_for(entry(message="billing", workflow="Check")) == "billing"
    assert category_for(entry(message="do not use any type assertions")) == "lint"
    assert category_for(entry(message="cannot find name foo", step="typecheck")) == "typecheck"
    assert category_for(entry(message="1 test failed", step="pytest")) == "test"
    assert category_for(entry(message="something else", job="other", step="x")) == "other"


def test_score_is_the_documented_product():
    settings = ScoreSettings(
        default_severity=2.0,
        default_tractability=0.4,
        frequency_cap=20,
        severity={"PR Checks": 3.0},
        tractability={"lint": 0.5},
    )
    score, inputs = score_entry(entry(), settings)
    assert score == 3 * 3.0 * 0.5
    assert inputs == {
        "frequency": 3.0,
        "severity": 3.0,
        "tractability": 0.5,
        "category": "lint",
        "formula": "frequency * severity * tractability",
        "count": 3,
        "frequency_cap": 20,
    }


def test_frequency_is_capped():
    settings = ScoreSettings(frequency_cap=5, severity={}, tractability={})
    _, inputs = score_entry(entry(count=100), settings)
    assert inputs["frequency"] == 5.0


def test_billing_scores_low():
    settings = ScoreSettings(severity={}, tractability={"billing": 0.0}, default_tractability=0.4)
    score, inputs = score_entry(entry(message="account payments have failed", count=9), settings)
    assert inputs["category"] == "billing"
    assert score == 0.0


def test_entries_are_sorted_by_score():
    settings = ScoreSettings(tractability={"lint": 0.9}, severity={"PR Checks": 3.0})
    low = entry(signature="low", count=1, step="other", message="unknown thing", job="x")
    high = entry(signature="high", count=5)
    ranked = score_entries([low, high], settings)
    assert [row[0].signature for row in ranked] == ["high", "low"]
