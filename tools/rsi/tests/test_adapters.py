# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
"""Adapters against canned CLI output."""

import json
from pathlib import Path

from rsi.adapters.base import CommandError
from rsi.adapters.github_actions import GitHubActionsAdapter
from rsi.adapters.orca_agents import OrcaAgentsAdapter
from rsi.config import Config, GitHubSource, OrcaSource, StoreSettings
from rsi.events import dedupe


class FakeRunner:
    """Dispatch on a substring of the joined command."""

    def __init__(self, routes):
        self.routes = routes
        self.calls = []

    def __call__(self, args):
        self.calls.append(args)
        joined = " ".join(args)
        for needle, value in self.routes.items():
            if needle in joined:
                return json.dumps(value)
        raise CommandError(f"unexpected command: {joined}")

    def json(self, args):
        return json.loads(self(args))


def github_config():
    return Config(
        store=StoreSettings(directory=Path("unused")),
        github=GitHubSource(
            repos=("o/r",),
            limit=10,
            max_failed_runs=5,
            lookback_days=3650,
            exclude_workflows=("Dependabot Updates",),
        ),
    )


RUNS = [
    {
        "databaseId": 1,
        "workflowName": "PR Checks",
        "conclusion": "failure",
        "createdAt": "2026-12-23T20:00:00Z",
        "url": "https://example/run/1",
    },
    {
        "databaseId": 2,
        "workflowName": "Dependabot Updates",
        "conclusion": "failure",
        "createdAt": "2026-12-23T20:00:00Z",
        "url": "https://example/run/2",
    },
]
JOBS = {
    "jobs": [
        {
            "id": 11,
            "name": "code quality",
            "conclusion": "failure",
            "steps": [{"name": "oxlint", "conclusion": "failure"}],
        }
    ]
}
ANNOTATIONS = [
    {
        "annotation_level": "failure",
        "path": "src/main/fish.ts",
        "message": "Do not use any type assertions on line 153 of fish.ts",
    }
]


def test_github_adapter_emits_one_event_per_failed_job():
    runner = FakeRunner(
        {
            "run list": RUNS,
            "actions/runs/1/jobs": JOBS,
            "check-runs/11/annotations": ANNOTATIONS,
        }
    )
    events = GitHubActionsAdapter(runner).collect(github_config())
    assert len(events) == 1
    event = events[0]
    assert event.repo == "o/r"
    assert event.step == "oxlint"
    assert event.paths == ["src/main/fish.ts"]
    assert event.url == "https://example/run/1"
    assert "type assertions" in event.message


def test_github_adapter_skips_excluded_workflows():
    runner = FakeRunner({"run list": RUNS, "actions/runs/1/jobs": JOBS, "annotations": ANNOTATIONS})
    config = Config(
        store=StoreSettings(directory=Path("unused")),
        github=GitHubSource(
            repos=("o/r",),
            limit=10,
            max_failed_runs=5,
            lookback_days=3650,
            exclude_workflows=("PR Checks", "Dependabot Updates"),
        ),
    )
    assert GitHubActionsAdapter(runner).collect(config) == []


def test_github_adapter_records_billing_as_generic_then_step():
    billing = [
        {
            "annotation_level": "failure",
            "message": (
                "The job was not started because recent account payments have failed or "
                "your spending limit needs to be increased. Please check the 'Billing & "
                "plans' section in your settings"
            ),
        }
    ]
    runner = FakeRunner(
        {"run list": RUNS, "actions/runs/1/jobs": JOBS, "check-runs/11/annotations": billing}
    )
    events = GitHubActionsAdapter(runner).collect(github_config())
    assert events[0].error_kind == "billing"
    entry = dedupe(events)[0]
    assert "billing" in entry.message or "account payments" in entry.message
    assert entry.canonical.endswith("step=oxlint;message=")


ORCA_PAYLOAD = {
    "result": {
        "messages": [
            {
                "id": "msg_1",
                "type": "escalation",
                "from": "structworker_1",
                "subject": "Usage limit reached for worker",
                "body": "The provider returned a usage limit error.",
                "payload": {"taskId": "task_1"},
            },
            {
                "id": "msg_2",
                "type": "status",
                "from": "someone",
                "subject": "ignored",
                "body": "",
            },
        ]
    }
}


def test_orca_adapter_filters_types_and_classifies():
    runner = FakeRunner({"inbox": ORCA_PAYLOAD})
    config = Config(
        store=StoreSettings(directory=Path("unused")),
        orca=OrcaSource(
            command=("orca", "orchestration", "inbox", "--json"), types=("escalation",)
        ),
    )
    events = OrcaAgentsAdapter(runner).collect(config)
    assert len(events) == 1
    assert events[0].error_kind == "usage_limit"
    assert events[0].repo == "task_1"
    assert events[0].job == "structworker_1"


def test_orca_adapter_reports_a_missing_command():
    runner = FakeRunner({})
    config = Config(
        store=StoreSettings(directory=Path("unused")),
        orca=OrcaSource(command=("orca", "missing", "--json"), types=("escalation",)),
    )
    events = OrcaAgentsAdapter(runner).collect(config)
    assert events[0].error_kind == "adapter_error"
