# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
"""The CLI on a seeded store: no network, no credentials."""

import json

from rsi.cli import main
from rsi.events import Event
from rsi.store import Store


def seed(tmp_path):
    store = Store(tmp_path)
    store.append_events(
        [
            Event(
                source="github_actions",
                repo="epsilon-records/epsilonkit",
                workflow="PR Checks",
                job="code quality",
                step="oxlint",
                message="do not use any type assertions",
                url="https://example/run/1",
                occurred_at="2026-12-23T20:00:00Z",
                key="github:1",
            )
        ]
    )
    return store


def test_score_json_reads_the_store(tmp_path, capsys):
    seed(tmp_path)
    assert main(["--store", str(tmp_path), "score", "--json"]) == 0
    rows = json.loads(capsys.readouterr().out)
    assert rows[0]["signature"]
    assert rows[0]["score_inputs"]["formula"] == "frequency * severity * tractability"


def test_demo_writes_a_proposal_to_the_store(tmp_path, capsys):
    store = seed(tmp_path)
    assert main(["--store", str(tmp_path), "demo", "--json"]) == 0
    record = json.loads(capsys.readouterr().out)
    assert record["status"] == "proposed"
    assert record["route"]["target"] == "epsilon-records/epsilonkit"
    assert len(store.proposals()) == 1


def test_list_handles_an_empty_store(tmp_path, capsys):
    assert main(["--store", str(tmp_path), "list"]) == 0
    assert "run ingest first" in capsys.readouterr().out
