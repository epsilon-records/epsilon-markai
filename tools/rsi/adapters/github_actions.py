# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
"""GitHub Actions failures, read through the ``gh`` command.

One event is emitted per failed job of a failed run. The signature keeps the
workflow, the failed step and the first specific failure annotation, so the
same broken check across many pushes collapses to one entry. A run whose only
diagnosis is the account-billing block still produces an event; its message
records the block and the scorer treats it as barely tractable.

The adapter reads only. It never dispatches, reruns or comments.
"""

from datetime import UTC, datetime, timedelta

from rsi.adapters.base import CommandError
from rsi.events import Event, is_generic, normalize_message


class GitHubActionsAdapter:
    """Collect failed runs for every repository in the config."""

    name = "github_actions"

    def __init__(self, runner):
        self.runner = runner

    def collect(self, config):
        events = []
        cutoff = datetime.now(UTC) - timedelta(days=config.github.lookback_days)
        for repo in config.github.repos:
            try:
                events.extend(self._collect_repo(repo, config, cutoff))
            except CommandError as error:
                events.append(
                    Event(
                        source=self.name,
                        repo=repo,
                        message=f"adapter error: {error}",
                        key=f"{self.name}:{repo}:adapter-error",
                        workflow="adapter",
                        job="adapter",
                        error_kind="adapter_error",
                    )
                )
        return events

    def _collect_repo(self, repo, config, cutoff):
        runs = self.runner.json(
            [
                "gh",
                "run",
                "list",
                "-R",
                repo,
                "--limit",
                str(config.github.limit),
                "--json",
                "databaseId,workflowName,name,conclusion,createdAt,url",
            ]
        )
        failed = []
        for run in runs:
            if run.get("conclusion") != "failure":
                continue
            if run.get("workflowName") in config.github.exclude_workflows:
                continue
            if not _after(run.get("createdAt", ""), cutoff):
                continue
            failed.append(run)
        failed = failed[: config.github.max_failed_runs]

        events = []
        for run in failed:
            try:
                events.extend(self._collect_run(repo, run))
            except CommandError as error:
                events.append(self._adapter_error(repo, run, error))
        return events

    def _adapter_error(self, repo, run, error):
        return Event(
            source=self.name,
            repo=repo,
            workflow=run.get("workflowName", ""),
            job="adapter",
            message=f"adapter error: {error}",
            error_kind="adapter_error",
            url=run.get("url", ""),
            occurred_at=_stamp(run.get("createdAt", "")),
            key=f"{self.name}:{repo}:{run.get('databaseId')}:adapter-error",
        )

    def _collect_run(self, repo, run):
        run_id = run.get("databaseId")
        jobs = self.runner.json(["gh", "api", f"repos/{repo}/actions/runs/{run_id}/jobs"])
        events = []
        for job in jobs.get("jobs", []):
            if job.get("conclusion") != "failure":
                continue
            events.append(self._event_for_job(repo, run, job))
        return events

    def _event_for_job(self, repo, run, job):
        job_id = job.get("id")
        step = _failed_step(job) or job.get("name", "")
        annotations = []
        try:
            annotations = self.runner.json(
                ["gh", "api", f"repos/{repo}/check-runs/{job_id}/annotations"]
            )
        except CommandError:
            annotations = []
        messages = [
            annotation.get("message", "")
            for annotation in annotations
            if annotation.get("annotation_level") == "failure" and annotation.get("message")
        ]
        specific = next((m for m in messages if not is_generic(normalize_message(m))), "")
        fallback = f"{step or job.get('name', '')} failed"
        message = specific or (messages[0] if messages else "") or fallback
        paths = _unique([a.get("path", "") for a in annotations if a.get("path")])
        return Event(
            source=self.name,
            repo=repo,
            workflow=run.get("workflowName", ""),
            job=job.get("name", ""),
            step=step,
            message=message,
            conclusion=job.get("conclusion", ""),
            error_kind=_kind(message),
            url=run.get("url", ""),
            occurred_at=_stamp(run.get("createdAt", "")),
            paths=paths,
            key=f"{self.name}:{repo}:{run.get('databaseId')}:{job_id}",
            extra={"run_id": run.get("databaseId"), "job_id": job_id},
        )


def _failed_step(job):
    for step in job.get("steps", []):
        if step.get("conclusion") == "failure":
            return step.get("name", "")
    return ""


def _kind(message):
    text = normalize_message(message)
    if "billing" in text or "spending limit" in text or "account payments" in text:
        return "billing"
    if "timeout" in text or "timed out" in text:
        return "timeout"
    return "failure"


def _after(value, cutoff):
    stamp = _stamp(value)
    if not stamp:
        return True
    try:
        return datetime.fromisoformat(stamp) >= cutoff
    except ValueError:
        return True


def _stamp(value):
    return value.replace("Z", "+00:00") if value else ""


def _unique(values):
    seen = set()
    result = []
    for value in values:
        if value and value not in seen:
            seen.add(value)
            result.append(value)
    return result
