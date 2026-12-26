# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
"""Normalized events and the signature that collapses them.

Every adapter emits :class:`Event` objects with the same fields. A signature is
a stable hash of the parts that make two failures "the same failure": source,
repository or task, workflow or agent, failed step or error kind, and the
normalized message. Dedupe then folds many events into one :class:`Entry`.
"""

import hashlib
import re
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime

# Ordered, documented normalization. The goal is a signature that survives a
# new run, a new line number and a new commit hash, without merging two
# genuinely different failures.
_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
_TIMESTAMP = re.compile(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?")
_HEX = re.compile(r"\b[0-9a-fA-F]{7,40}\b")
_LINE_SUFFIX = re.compile(r":\d+(?::\d+)?\b")
_NUMBER = re.compile(r"\b\d+\b")
_SPACES = re.compile(r"\s+")

# Messages that carry no diagnosis. They must never become a signature on their
# own; the adapter falls back to the failed job or step name instead.
GENERIC_MESSAGES = frozenset(
    {
        "process completed with exit code 1.",
        "process completed with exit code 1",
        "process completed with exit code <n>.",
        "process completed with exit code <n>",
        "the job was not started because recent account payments have failed or your "
        "spending limit needs to be increased. please check the 'billing & plans' section "
        "in your settings",
    }
)


def now_iso():
    """The current time, UTC, to the second."""
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def normalize_message(text):
    """Collapse a raw excerpt to a stable, comparable string."""
    if not text:
        return ""
    text = _ANSI.sub("", text)
    text = _TIMESTAMP.sub("<ts>", text)
    text = _HEX.sub("<hash>", text)
    text = _LINE_SUFFIX.sub("", text)
    text = _NUMBER.sub("<n>", text)
    text = _SPACES.sub(" ", text).strip().lower()
    return text[:300]


def is_generic(message):
    """True when the normalized message diagnoses nothing on its own."""
    return message in GENERIC_MESSAGES or not message


@dataclass
class Event:
    """One normalized occurrence from one adapter.

    ``key`` is unique per occurrence so that re-ingesting the same run is
    idempotent. ``paths`` holds source files the evidence names, if any.
    """

    source: str
    message: str
    key: str
    repo: str = ""
    workflow: str = ""
    job: str = ""
    step: str = ""
    conclusion: str = ""
    error_kind: str = ""
    url: str = ""
    occurred_at: str = ""
    paths: list = field(default_factory=list)
    extra: dict = field(default_factory=dict)

    def to_json(self):
        return asdict(self)

    @classmethod
    def from_json(cls, data):
        known = set(cls.__dataclass_fields__)
        return cls(**{k: v for k, v in data.items() if k in known})


@dataclass(frozen=True)
class Signature:
    """The identity of a recurring failure."""

    value: str
    canonical: str

    def __str__(self):
        return self.value


def signature_for(event):
    """Build the signature for an event.

    GitHub failures are keyed by repository, workflow, job, failed step and the
    normalized message. Orca failures are keyed by task, agent and error kind.
    """
    message = normalize_message(event.message)
    if is_generic(message):
        message = ""
    if event.source == "github_actions":
        parts = [
            "github_actions",
            f"repo={event.repo}",
            f"workflow={event.workflow}",
            f"job={event.job}",
            f"step={event.step}",
            f"message={message}",
        ]
    elif event.source == "orca_agents":
        parts = [
            "orca_agents",
            f"task={event.repo}",
            f"agent={event.job}",
            f"kind={event.error_kind}",
            f"message={message}",
        ]
    else:
        parts = [event.source, f"subject={event.repo}", f"message={message}"]
    canonical = ";".join(parts)
    value = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]
    return Signature(value=value, canonical=canonical)


@dataclass
class Entry:
    """One deduped signature and everything known about it."""

    signature: str
    canonical: str
    source: str
    repo: str = ""
    workflow: str = ""
    job: str = ""
    step: str = ""
    error_kind: str = ""
    message: str = ""
    count: int = 0
    first_seen: str = ""
    last_seen: str = ""
    evidence: list = field(default_factory=list)
    paths: list = field(default_factory=list)

    def to_json(self):
        return asdict(self)

    def summary(self):
        where = self.repo or self.workflow or "unknown"
        what = self.step or self.job or self.error_kind or "failure"
        return f"{where}: {what} — {self.message or self.canonical}"


def _ordered_unique(values):
    seen = set()
    result = []
    for value in values:
        if value and value not in seen:
            seen.add(value)
            result.append(value)
    return result


def dedupe(events, evidence_cap=5):
    """Fold events into one entry per signature, preserving first/last seen.

    The input order does not matter for the counts, but it does decide which
    message and paths are shown. Later events win the displayed message, so a
    newer, more specific excerpt is preferred.
    """
    entries = {}
    for event in events:
        signature = signature_for(event)
        entry = entries.get(signature.value)
        if entry is None:
            entry = Entry(
                signature=signature.value,
                canonical=signature.canonical,
                source=event.source,
                repo=event.repo,
                workflow=event.workflow,
                job=event.job,
                step=event.step,
                error_kind=event.error_kind,
                message=normalize_message(event.message),
                first_seen=event.occurred_at,
                last_seen=event.occurred_at,
            )
            entries[signature.value] = entry
        entry.count += 1
        # Keep the newest excerpt for the report, generic or not. The signature
        # already ignores a generic message, so it cannot merge two jobs.
        if event.message:
            entry.message = normalize_message(event.message)
        if event.occurred_at:
            if not entry.first_seen or event.occurred_at < entry.first_seen:
                entry.first_seen = event.occurred_at
            if not entry.last_seen or event.occurred_at > entry.last_seen:
                entry.last_seen = event.occurred_at
        entry.paths = _ordered_unique([*entry.paths, *event.paths])
        entry.evidence = _ordered_unique([*entry.evidence, event.url])[-evidence_cap:]
    return sorted(entries.values(), key=lambda e: (-e.count, e.signature))
