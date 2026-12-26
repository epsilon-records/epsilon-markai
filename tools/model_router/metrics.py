# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
"""Owner metrics: a cost and quality summary per run and per task.

The summary is intentionally small and readable, and it is appended to the same
append-only store as the decisions. It never re-reads a provider or a ledger;
it only folds the decision records that were already written, so telemetry is
collected once.
"""

from collections import Counter

from rsi.events import now_iso


def _blank():
    return {
        "decisions": 0,
        "selected": 0,
        "fallbacks": 0,
        "deferred": 0,
        "estimated_cost_usd": 0.0,
        "providers": Counter(),
        "models": Counter(),
        "quality": Counter(),
        "quality_rank_sum": 0,
        "quality_ranked": 0,
    }


def _fold(summary, record, quality_rank):
    selection = record.get("selection", {})
    status = selection.get("status", record.get("status", "unknown"))
    summary["decisions"] += 1
    if status == "selected":
        summary["selected"] += 1
    elif status == "fallback":
        summary["fallbacks"] += 1
    elif status == "deferred":
        summary["deferred"] += 1
    summary["estimated_cost_usd"] = round(
        summary["estimated_cost_usd"] + float(selection.get("estimated_cost_usd") or 0.0), 6
    )
    if selection.get("provider"):
        summary["providers"][selection["provider"]] += 1
    if selection.get("model"):
        summary["models"][selection["model"]] += 1
    quality = selection.get("quality_class")
    if quality:
        summary["quality"][quality] += 1
        if quality_rank and quality in quality_rank:
            summary["quality_rank_sum"] += quality_rank[quality]
            summary["quality_ranked"] += 1
    return summary


def _finish(summary):
    result = dict(summary)
    result["providers"] = dict(sorted(summary["providers"].items()))
    result["models"] = dict(sorted(summary["models"].items()))
    result["quality"] = dict(sorted(summary["quality"].items()))
    ranked = summary["quality_ranked"]
    result["average_quality_rank"] = (
        round(summary["quality_rank_sum"] / ranked, 4) if ranked else None
    )
    del result["quality_rank_sum"]
    del result["quality_ranked"]
    return result


def summarize(decisions, quality_rank=None):
    """Fold decision records into totals, per-run and per-task summaries."""
    totals = _blank()
    runs = {}
    tasks = {}
    for record in decisions:
        for bucket, key in (
            (runs, record.get("run_id") or "default"),
            (tasks, record.get("task_id") or "default"),
        ):
            bucket.setdefault(key, _blank())
            _fold(bucket[key], record, quality_rank)
        _fold(totals, record, quality_rank)
    return {
        "at": now_iso(),
        "decisions": totals["decisions"],
        "totals": _finish(totals),
        "runs": {key: _finish(value) for key, value in sorted(runs.items())},
        "tasks": {key: _finish(value) for key, value in sorted(tasks.items())},
    }
