# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
"""Ordered routing and the fallback."""

from pathlib import Path

from rsi.config import Config, Integrations, Route, StoreSettings
from rsi.events import Entry
from rsi.route import route_entries, route_entry


def config(*routes):
    return Config(
        store=StoreSettings(directory=Path("unused")),
        routes=tuple(routes),
        integrations=Integrations(owner="natehouk"),
    )


def entry(**changes):
    base = {
        "signature": "abc",
        "canonical": "canonical",
        "source": "github_actions",
        "repo": "epsilon-records/epsilonkit",
        "workflow": "PR Checks",
        "job": "code quality",
    }
    return Entry(**{**base, **changes})


def test_first_matching_route_wins():
    first = Route(repo="epsilon-records/epsilonkit", action="orca_item", owner="a")
    second = Route(repo="epsilon-records/epsilonkit", action="propose_pr", owner="b")
    decision = route_entry(entry(), config(first, second))
    assert decision.action == "orca_item"
    assert decision.owner == "a"
    assert decision.matched == "route[0]"


def test_route_can_match_on_workflow():
    rule = Route(workflow="PR Checks", action="propose_pr", target="epsilon-records/epsilonkit")
    assert route_entry(entry(), config(rule)).action == "propose_pr"
    assert route_entry(entry(workflow="Other"), config(rule)).action == "orca_item"


def test_fallback_files_an_item_without_a_target():
    decision = route_entry(entry(), config())
    assert decision.action == "orca_item"
    assert decision.target == "epsilon-records/epsilonkit"
    assert decision.owner == "natehouk"
    assert decision.matched == "fallback"
    assert "nothing is merged" in decision.rollback.lower()


def test_route_entries_preserves_order():
    rows = route_entries([entry(signature="a"), entry(signature="b")], config())
    assert [row[0].signature for row in rows] == ["a", "b"]
