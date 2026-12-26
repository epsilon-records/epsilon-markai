# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
"""Orca agent failures and escalations, read through the Orca CLI.

The command is configurable because Orca's surface moves: the shipped default
is ``orca orchestration inbox --json``, which lists worker escalations. When a
build exposes ``orca bot work list --json``, set ``orca.command`` to it; this
adapter accepts either shape and normalizes the same fields.

Only read-only commands belong here. The adapter never answers mail, never
changes an item and never starts a worker.
"""

import json

from rsi.adapters.base import CommandError
from rsi.events import Event, normalize_message


class OrcaAgentsAdapter:
    """Collect escalations and task failures from the Orca CLI."""

    name = "orca_agents"

    def __init__(self, runner):
        self.runner = runner

    def collect(self, config):
        try:
            output = self.runner(list(config.orca.command))
            payload = json.loads(output)
        except (CommandError, json.JSONDecodeError) as error:
            return [
                Event(
                    source=self.name,
                    message=f"adapter error: {error}",
                    key=f"{self.name}:adapter-error",
                    workflow="adapter",
                    job="adapter",
                    error_kind="adapter_error",
                )
            ]
        events = []
        for message in _rows(payload)[: config.orca.limit]:
            if message.get("type") and message["type"] not in config.orca.types:
                continue
            events.append(self._event_for(message))
        return events

    def _event_for(self, message):
        subject = message.get("subject", "")
        body = message.get("body", "")
        payload = message.get("payload") or {}
        kind = _kind(subject, body, message.get("type", ""))
        identifier = message.get("id") or payload.get("taskId") or subject
        return Event(
            source=self.name,
            repo=message.get("taskId") or message.get("task") or payload.get("taskId") or "",
            workflow=message.get("type", ""),
            job=message.get("from", ""),
            step="",
            message=subject or normalize_message(body),
            error_kind=kind,
            conclusion=message.get("type", ""),
            url=message.get("url", ""),
            occurred_at=message.get("createdAt") or message.get("timestamp") or "",
            key=f"{self.name}:{identifier}",
            extra={"body": normalize_message(body)[:300]},
        )


def _rows(payload):
    """Accept the inbox shape and the bot work list shape."""
    result = payload.get("result", payload)
    for key in ("messages", "work", "items", "tasks", "escalations"):
        value = result.get(key) if isinstance(result, dict) else None
        if isinstance(value, list):
            return value
    return []


def _kind(subject, body, message_type):
    text = f"{subject} {body}".lower()
    if "usage limit" in text or "rate limit" in text or "quota" in text:
        return "usage_limit"
    if "billing" in text or "spending limit" in text:
        return "billing"
    if "gone quiet" in text or "stalled" in text or "no output" in text:
        return "stalled"
    if "task failure" in text or "task failed" in text or "did not finish" in text:
        return "task_failure"
    if message_type == "escalation":
        return "escalation"
    if message_type == "worker_done":
        return "worker_done"
    return "failure"
