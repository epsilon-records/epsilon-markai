# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
"""Signature, normalization and dedupe."""

from rsi.events import Event, dedupe, is_generic, normalize_message, signature_for


def gh_event(**changes):
    base = {
        "source": "github_actions",
        "repo": "epsilon-records/epsilonkit",
        "workflow": "PR Checks",
        "job": "code quality",
        "step": "oxlint",
        "message": "Do not use any type assertions on line 153 of fish.ts",
        "url": "https://github.com/epsilon-records/epsilonkit/actions/runs/1",
        "occurred_at": "2026-12-23T20:00:00Z",
        "key": "github_actions:1:1",
    }
    return Event(**{**base, **changes})


def test_normalize_collapses_noise_but_keeps_words():
    first = normalize_message(
        "\x1b[31mError at 2026-12-23T20:00:00Z deadbeef1 in file.ts:153\x1b[0m"
    )
    second = normalize_message("Error at 2026-12-23T21:00:00Z deadbeef2 in file.ts:900")
    assert first == second
    assert "file.ts" in first
    assert "153" not in first


def test_generic_messages_are_recognized():
    assert is_generic(normalize_message("Process completed with exit code 1."))
    assert is_generic(normalize_message(""))
    assert not is_generic(normalize_message("Cannot find name 'foo'"))


def test_signature_is_stable_across_runs_and_ignores_line_numbers():
    one = signature_for(gh_event())
    two = signature_for(gh_event(message="Do not use any type assertions on line 900 of fish.ts"))
    assert one.value == two.value
    assert one.canonical.startswith("github_actions;repo=epsilon-records/epsilonkit")


def test_signature_changes_with_the_failed_step():
    assert signature_for(gh_event()).value != signature_for(gh_event(step="typecheck")).value


def test_signature_falls_back_to_step_for_generic_messages():
    one = signature_for(gh_event(message="Process completed with exit code 1.", step="lint"))
    two = signature_for(gh_event(message="", step="lint"))
    assert one.value == two.value


def test_orca_signature_uses_task_agent_and_kind():
    signature = signature_for(
        Event(
            source="orca_agents",
            repo="task_1",
            job="worker_1",
            error_kind="usage_limit",
            message="Usage limit reached",
            key="orca:1",
        )
    )
    assert signature.canonical.startswith("orca_agents;task=task_1;agent=worker_1")


def test_dedupe_counts_and_orders_evidence():
    events = [
        gh_event(key="a", url="https://example/1", occurred_at="2026-12-20T00:00:00Z"),
        gh_event(key="b", url="https://example/2", occurred_at="2026-12-22T00:00:00Z"),
        gh_event(key="c", url="https://example/2", occurred_at="2026-12-21T00:00:00Z"),
    ]
    entries = dedupe(events)
    assert len(entries) == 1
    entry = entries[0]
    assert entry.count == 3
    assert entry.first_seen == "2026-12-20T00:00:00Z"
    assert entry.last_seen == "2026-12-22T00:00:00Z"
    assert entry.evidence == ["https://example/1", "https://example/2"]


def test_dedupe_keeps_distinct_steps_apart():
    entries = dedupe([gh_event(key="a"), gh_event(key="b", step="typecheck")])
    assert len(entries) == 2
