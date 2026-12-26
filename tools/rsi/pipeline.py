# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
"""The pipeline: ingest -> dedupe -> score -> route -> propose -> handoff.

The functions are small and side-effect-free where they can be, so the CLI and
the tests call the same code. Only :func:`ingest` appends events, and only
:func:`run_demo` writes a proposal and its two handoff receipts.
"""

from rsi.adapters import build_adapters
from rsi.events import dedupe, now_iso
from rsi.integrations import build_approval_gate, build_remediation_adapter
from rsi.propose import build_finding, build_proposal
from rsi.route import route_entry
from rsi.score import category_for, score_entries, score_entry

# A failure the account-billing block causes is not code-fixable. The demo
# skips it and says so, rather than proposing a change that cannot work.
UNFIXABLE_CATEGORIES = frozenset({"billing"})
UNFIXABLE_KINDS = frozenset({"billing", "adapter_error"})


def ingest(config, store, runner, sources=None):
    """Run the adapters, append new events, and record the run."""
    adapters = build_adapters(config, runner)
    if sources:
        adapters = [adapter for adapter in adapters if adapter.name in sources]
    collected = []
    per_source = {}
    for adapter in adapters:
        events = adapter.collect(config)
        per_source[adapter.name] = len(events)
        collected.extend(events)
    new = store.append_events(collected)
    record = {
        "at": now_iso(),
        "sources": sorted(per_source),
        "collected": len(collected),
        "new": len(new),
        "duplicates": len(collected) - len(new),
        "per_source": per_source,
    }
    store.append_run(record)
    return record


def entries(config, store):
    """The deduped entries for everything in the store."""
    return dedupe(store.events())


def ranked(config, store):
    """Scored entries, richest first."""
    return score_entries(entries(config, store), config.score)


def routable(config, store):
    """Scored entries that are worth proposing, with the skipped ones named."""
    skipped = []
    usable = []
    for entry, score, inputs in ranked(config, store):
        if inputs["category"] in UNFIXABLE_CATEGORIES or entry.error_kind in UNFIXABLE_KINDS:
            skipped.append((entry, score, inputs))
        else:
            usable.append((entry, score, inputs))
    return usable, skipped


def run_demo(config, store, execute_approval=False):
    """Run the whole loop once and return the proposal and its handoffs."""
    usable, skipped = routable(config, store)
    if not usable:
        return {
            "at": now_iso(),
            "status": "nothing_fixable",
            "skipped": [_skip_record(entry, score, inputs) for entry, score, inputs in skipped],
            "note": (
                "Every recurring failure is an unfixable account-billing or adapter "
                "block, so there is no code change to propose."
            ),
        }

    entry, score, inputs = usable[0]
    decision = route_entry(entry, config)
    finding = build_finding(entry, score, inputs, decision)
    proposal = build_proposal(entry, score, inputs, decision, finding)

    remediation_receipt = None
    if decision.action == "propose_pr":
        adapter = build_remediation_adapter(config.integrations.remediation, store)
        remediation_receipt = adapter.submit_finding(finding)
    approval = build_approval_gate(config.integrations.approval, store, execute=execute_approval)
    approval_receipt = approval.request_approval(proposal)

    record = {
        "at": now_iso(),
        "status": "proposed",
        "signature": entry.signature,
        "summary": entry.summary(),
        "score": score,
        "score_inputs": inputs,
        "route": {
            "action": decision.action,
            "target": decision.target,
            "owner": decision.owner,
            "matched": decision.matched,
            "reason": decision.reason,
        },
        "remediation": remediation_receipt,
        "approval": approval_receipt,
        "skipped": [_skip_record(e, s, i) for e, s, i in skipped],
        "proposal": proposal,
    }
    store.append_proposal(record)
    return record


def _skip_record(entry, score, inputs):
    return {
        "signature": entry.signature,
        "summary": entry.summary(),
        "category": inputs["category"],
        "score": score,
        "reason": "not code-fixable",
    }


def describe(entry, score, inputs, config):
    """A one-line, human-readable view of a scored entry."""
    decision = route_entry(entry, config)
    return (
        f"{score:>8.2f}  {entry.signature}  x{entry.count:<3} "
        f"[{inputs['category']}]  -> {decision.action} {decision.target or '(none)'}"
    )


def category_of(entry, config):
    """Expose the category for reports without importing score everywhere."""
    return category_for(entry)


__all__ = [
    "category_of",
    "describe",
    "entries",
    "ingest",
    "ranked",
    "routable",
    "run_demo",
    "score_entry",
]
