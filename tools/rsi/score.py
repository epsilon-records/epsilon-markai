# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
"""A transparent score: frequency x severity x tractability.

Nothing here is a model. Every input is read from the config or derived by a
rule that is visible in this file, and the full input record is stored beside
the score, so a reviewer can recompute it by hand.

* **frequency** - the number of occurrences, capped by ``score.frequency_cap``
  so that one noisy job cannot drown out everything else.
* **severity** - from ``score.severity`` by workflow name, else
  ``score.default_severity``.
* **tractability** - from ``score.tractability`` by category, else
  ``score.default_tractability``. The category is derived from the message.

Categories are deliberately small and textual:

* ``billing`` - an account or spending block. Not code-fixable.
* ``infrastructure`` - a runner, network or timeout problem.
* ``lint`` / ``format`` / ``typecheck`` / ``test`` - a code change can fix it.
"""

import math

CATEGORY_RULES = (
    ("billing", ("billing", "spending limit", "account payments", "payment failed")),
    (
        "infrastructure",
        (
            "timeout",
            "timed out",
            "no space",
            "out of memory",
            "oom",
            "network",
            "runner",
            "flaky",
            "connection reset",
        ),
    ),
    ("format", ("ruff format", "would be reformatted", "prettier", "format")),
    ("lint", ("oxlint", "eslint", "ruff check", "lint", "type assertion")),
    ("typecheck", ("typecheck", "type error", "tsc", "does not exist on type", "cannot find name")),
    ("test", ("test", "assert", "pytest", "vitest", "jest")),
)


def category_for(entry):
    """The first category whose keyword appears in the entry, else ``other``."""
    haystack = f"{entry.workflow} {entry.job} {entry.step} {entry.message}".lower()
    for category, keywords in CATEGORY_RULES:
        if any(keyword in haystack for keyword in keywords):
            return category
    return "other"


def frequency_for(entry, settings):
    return float(min(entry.count, settings.frequency_cap))


def severity_for(entry, settings):
    for key in (entry.workflow, entry.job, entry.error_kind, entry.source):
        if key and key in settings.severity:
            return settings.severity[key]
    return settings.default_severity


def tractability_for(entry, settings):
    category = category_for(entry)
    if category in settings.tractability:
        return settings.tractability[category]
    return settings.default_tractability


def score_entry(entry, settings):
    """Return ``(score, inputs)`` where inputs is the full, stored record."""
    frequency = frequency_for(entry, settings)
    severity = severity_for(entry, settings)
    tractability = tractability_for(entry, settings)
    score = frequency * severity * tractability
    category = category_for(entry)
    return round(score, 4), {
        "frequency": frequency,
        "severity": severity,
        "tractability": tractability,
        "category": category,
        "formula": "frequency * severity * tractability",
        "count": entry.count,
        "frequency_cap": settings.frequency_cap,
    }


def score_entries(entries, settings):
    """Score every entry and return them richest first."""
    scored = []
    for entry in entries:
        score, inputs = score_entry(entry, settings)
        scored.append((entry, score, inputs))
    return sorted(scored, key=lambda row: (-row[1], row[0].signature))


def log_frequency(count):
    """A helper kept for reports that prefer a compressed count."""
    return round(math.log2(count + 1), 4)
