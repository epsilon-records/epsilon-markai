# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
"""The append-only on-disk store.

Everything the inbox knows is a line of JSON in one of three logs. Nothing is
ever rewritten in place, so the trail from an ingestion run to a proposal can
be read back in order and audited. There is no database and no daemon.

Files:

* ``events.jsonl`` - one normalized event per line, with its source evidence.
* ``ingest-runs.jsonl`` - one record per adapter run, with counts and time.
* ``proposals.jsonl`` - one record per proposal and its two handoffs.

The ``seen`` helper keeps ingestion idempotent by event key.
"""

import json
import os
import tempfile
from pathlib import Path

from rsi.events import Event


def append_jsonl(path, records):
    """Append records to a JSONL file atomically at the record level."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as out:
        for record in records:
            out.write(json.dumps(record, sort_keys=True) + "\n")
        out.flush()
        os.fsync(out.fileno())


def read_jsonl(path):
    """Read a JSONL file, skipping nothing: a bad line is a real error."""
    if not path.exists():
        return []
    records = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError as error:
            raise ValueError(f"{path}:{number}: not valid JSON: {error}") from None
    return records


def write_json(path, data):
    """Write a small JSON file atomically, readable by its owner only."""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            json.dump(data, out, indent=2, sort_keys=True)
            out.write("\n")
            out.flush()
            os.fsync(out.fileno())
        Path(temporary).replace(path)
    except BaseException:
        Path(temporary).unlink()
        raise


class Store:
    """The JSONL logs under one directory."""

    def __init__(self, directory):
        self.directory = Path(directory)

    @property
    def events_path(self):
        return self.directory / "events.jsonl"

    @property
    def runs_path(self):
        return self.directory / "ingest-runs.jsonl"

    @property
    def proposals_path(self):
        return self.directory / "proposals.jsonl"

    def events(self):
        return [Event.from_json(row) for row in read_jsonl(self.events_path)]

    def event_keys(self):
        return {row.get("key") for row in read_jsonl(self.events_path)}

    def append_events(self, events):
        new = [event for event in events if event.key not in self.event_keys()]
        append_jsonl(self.events_path, [event.to_json() for event in new])
        return new

    def append_run(self, record):
        append_jsonl(self.runs_path, [record])

    def runs(self):
        return read_jsonl(self.runs_path)

    def append_proposal(self, record):
        append_jsonl(self.proposals_path, [record])

    def proposals(self):
        return read_jsonl(self.proposals_path)

    def write_artifact(self, name, data):
        """Write a readable artifact for a human, beside the logs."""
        write_json(self.directory / "outbox" / name, data)
        return self.directory / "outbox" / name
