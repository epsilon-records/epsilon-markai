# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
"""The append-only JSONL store."""

from rsi.events import Event
from rsi.store import Store, read_jsonl


def event(key, message="boom"):
    return Event(source="github_actions", repo="r", message=message, key=key)


def test_append_is_idempotent_by_key(tmp_path):
    store = Store(tmp_path)
    assert len(store.append_events([event("a"), event("b")])) == 2
    assert store.append_events([event("a"), event("c")]) == [event("c")]
    assert len(store.events()) == 3


def test_runs_and_proposals_are_append_only(tmp_path):
    store = Store(tmp_path)
    store.append_run({"at": "t1", "new": 1})
    store.append_run({"at": "t2", "new": 2})
    store.append_proposal({"at": "t3", "signature": "abc"})
    assert [row["at"] for row in store.runs()] == ["t1", "t2"]
    assert store.proposals()[0]["signature"] == "abc"


def test_write_artifact_is_readable(tmp_path):
    store = Store(tmp_path)
    path = store.write_artifact("remediation-abc.json", {"signature": "abc"})
    assert path.exists()
    assert "abc" in path.read_text(encoding="utf-8")


def test_read_jsonl_reports_a_bad_line(tmp_path):
    path = tmp_path / "bad.jsonl"
    path.write_text("{}\nnot json\n", encoding="utf-8")
    try:
        read_jsonl(path)
    except ValueError as error:
        assert "bad.jsonl:2" in str(error)
    else:  # pragma: no cover - a failure here is the assertion.
        raise AssertionError("a malformed line must fail")
