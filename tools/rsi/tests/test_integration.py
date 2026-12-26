# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
"""The whole loop on a small fixture set: ingest -> dedupe -> score -> route -> propose."""

import json
from pathlib import Path

import rsi.pipeline as pipeline
from rsi.config import (
    Config,
    GitHubSource,
    Integrations,
    Route,
    ScoreSettings,
    StoreSettings,
)
from rsi.events import Event, now_iso
from rsi.pipeline import entries, ingest, ranked, routable, run_demo
from rsi.store import Store


def lint_event(index, occurred_at):
    return Event(
        source="github_actions",
        repo="epsilon-records/epsilonkit",
        workflow="PR Checks",
        job="code quality",
        step="oxlint",
        message="Do not use any type assertions on line 153 of fish.ts",
        url=f"https://example/run/{index}",
        occurred_at=occurred_at,
        key=f"github:{index}",
    )


def billing_event(index):
    return Event(
        source="github_actions",
        repo="epsilon-records/epsilonkit",
        workflow="PR Checks",
        job="package",
        step="install",
        message="The job was not started because recent account payments have failed.",
        url=f"https://example/run/billing/{index}",
        occurred_at="2026-12-23T00:00:00Z",
        key=f"github:billing:{index}",
    )


def fixture_config():
    return Config(
        store=StoreSettings(directory=Path("unused")),
        github=GitHubSource(repos=("epsilon-records/epsilonkit",)),
        score=ScoreSettings(
            severity={"PR Checks": 3.0},
            tractability={"lint": 0.9, "billing": 0.0},
            default_tractability=0.4,
        ),
        routes=(
            Route(
                repo="epsilon-records/epsilonkit",
                workflow="PR Checks",
                action="propose_pr",
                target="epsilon-records/epsilonkit",
                owner="natehouk",
                proposed_fix="Remove the type assertions.",
                blast_radius="One test file.",
                rollback="Close the draft PR.",
            ),
        ),
        integrations=Integrations(owner="natehouk"),
    )


def seeded_store(tmp_path):
    store = Store(tmp_path)
    events = [
        lint_event(1, "2026-12-20T00:00:00Z"),
        lint_event(2, "2026-12-21T00:00:00Z"),
        lint_event(3, "2026-12-22T00:00:00Z"),
        billing_event(1),
        billing_event(2),
    ]
    store.append_events(events)
    return store


def test_fixture_dedupes_to_two_signatures(tmp_path):
    store = seeded_store(tmp_path)
    config = fixture_config()
    assert len(entries(config, store)) == 2


def test_routable_skips_the_billing_block(tmp_path):
    store = seeded_store(tmp_path)
    config = fixture_config()
    usable, skipped = routable(config, store)
    assert len(usable) == 1
    assert usable[0][0].step == "oxlint"
    assert len(skipped) == 1
    assert skipped[0][2]["category"] == "billing"


def test_demo_writes_a_proposal_and_both_handoffs(tmp_path):
    store = seeded_store(tmp_path)
    config = fixture_config()
    record = run_demo(config, store)
    assert record["status"] == "proposed"
    assert record["route"]["action"] == "propose_pr"
    assert record["remediation"]["opened_pull_request"] is False
    assert record["remediation"]["status"] == "stubbed"
    assert record["approval"]["status"] == "pending"
    assert record["score"] == 3 * 3.0 * 0.9
    assert "Rollback" in record["proposal"]["description"]
    assert len(store.proposals()) == 1
    # The two handoff receipts are on disk for a reviewer.
    outbox = sorted(path.name for path in (tmp_path / "outbox").iterdir())
    signature = record["signature"]
    assert f"remediation-{signature}.json" in outbox
    assert f"approval-{signature}.json" in outbox


def test_ingest_is_idempotent_and_records_the_run(tmp_path):
    store = Store(tmp_path)
    config = fixture_config()

    class Adapter:
        name = "fake"

        def collect(self, _config):
            return [lint_event(1, "2026-12-20T00:00:00Z")]

    class Runner:
        pass

    original = pipeline.build_adapters
    pipeline.build_adapters = lambda _config, _runner: [Adapter()]
    try:
        first = ingest(config, store, Runner())
        second = ingest(config, store, Runner())
    finally:
        pipeline.build_adapters = original
    assert first["new"] == 1
    assert second["new"] == 0
    assert second["duplicates"] == 1
    assert len(store.runs()) == 2
    assert json.loads(json.dumps(first))["at"] == first["at"]


def test_ranked_prefers_the_recurring_lint(tmp_path):
    store = seeded_store(tmp_path)
    config = fixture_config()
    top = ranked(config, store)[0][0]
    assert top.step == "oxlint"
    assert top.count == 3


def test_demo_says_so_when_only_billing_recurs(tmp_path):
    store = Store(tmp_path)
    store.append_events([billing_event(1), billing_event(2)])
    config = fixture_config()
    record = run_demo(config, store)
    assert record["status"] == "nothing_fixable"
    assert "billing" in record["note"]
    assert record["skipped"]
    assert now_iso()
