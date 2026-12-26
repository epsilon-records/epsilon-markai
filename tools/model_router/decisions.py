# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
"""The append-only decision log and the metrics report.

The store reuses the helpers that ``rsi.store`` already ships, so decisions
and the self-improvement inbox are written the same way, with the same atomic
append and the same strict reader. Nothing is ever rewritten:

* ``decisions.jsonl`` - one full decision record per line. It holds the request,
  the whole scored candidate table, every fallback attempt, the quota states,
  the budget check and the chosen launch options.
* ``metrics.jsonl`` - one owner metrics summary per line, appended by
  ``report`` after it reads the decisions. The report is itself auditable.

No secret is read, written or logged. A quota source is recorded by name only.
"""

from pathlib import Path

from rsi.events import now_iso
from rsi.store import append_jsonl, read_jsonl

SCHEMA = 1


def build_record(decision, ledger_name=""):
    """Add the identity and timestamp a stored decision needs."""
    return {
        "schema": SCHEMA,
        "at": now_iso(),
        "run_id": decision["request"]["run_id"],
        "task_id": decision["request"]["task_id"],
        "task_type": decision["request"]["task_type"],
        "ledger": ledger_name or decision["budget"].get("ledger", ""),
        **decision,
    }


class RouterStore:
    """The JSONL decision log and metrics report under one directory."""

    def __init__(self, directory):
        self.directory = Path(directory)

    @property
    def decisions_path(self):
        return self.directory / "decisions.jsonl"

    @property
    def metrics_path(self):
        return self.directory / "metrics.jsonl"

    def append_decision(self, record):
        append_jsonl(self.decisions_path, [record])
        return record

    def decisions(self):
        return read_jsonl(self.decisions_path)

    def append_metrics(self, record):
        append_jsonl(self.metrics_path, [record])
        return record

    def metrics(self):
        return read_jsonl(self.metrics_path)
