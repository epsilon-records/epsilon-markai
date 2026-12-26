# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
"""Draft the smallest proposal that carries its own evidence.

A proposal is plain data: a title, a "done means", and a description with the
evidence links, the blast radius and the rollback. It is written before either
handoff, so the same object can go to the remediation orchestrator (item 736)
and to the approval inbox (item 897).
"""

from rsi.events import now_iso
from rsi.integrations.remediation import Finding


def _evidence_lines(entry):
    if not entry.evidence:
        return "- (no link was captured)"
    return "\n".join(f"- {url}" for url in entry.evidence)


def build_finding(entry, score, inputs, decision):
    """Build the :class:`Finding` handed to remediation."""
    return Finding(
        signature=entry.signature,
        source=entry.source,
        target=decision.target,
        owner=decision.owner,
        summary=entry.summary(),
        message=entry.message,
        evidence=list(entry.evidence),
        paths=list(entry.paths),
        score=score,
        score_inputs=dict(inputs),
        proposed_fix=decision.proposed_fix,
        blast_radius=decision.blast_radius,
        rollback=decision.rollback,
        created_at=now_iso(),
    )


def build_proposal(entry, score, inputs, decision, finding):
    """Build the human-facing proposal for the approval inbox."""
    where = entry.repo or entry.workflow or "unknown"
    title = f"RSI: fix recurring {entry.error_kind or 'CI'} failure in {where}"
    done_means = (
        f"The signature {entry.signature} stops recurring in {decision.target}: "
        "the fix is merged by a person, or the entry is explicitly dismissed."
    )
    description = "\n".join(
        [
            f"## Recurring failure: {entry.summary()}",
            "",
            f"- Signature: `{entry.signature}`",
            f"- Source: `{entry.source}`",
            f"- Occurrences: {entry.count} (first {entry.first_seen or 'unknown'}, "
            f"last {entry.last_seen or 'unknown'})",
            f"- Score: {score} = frequency {inputs['frequency']} x severity "
            f"{inputs['severity']} x tractability {inputs['tractability']} "
            f"({inputs['category']})",
            "",
            "### Evidence",
            _evidence_lines(entry),
            "",
            "### Smallest fix",
            decision.proposed_fix
            or "(remediation drafts the smallest fix from the evidence above)",
            "",
            "### Blast radius",
            decision.blast_radius
            or f"One change in {decision.target}; no other repository is touched.",
            "",
            "### Rollback",
            decision.rollback,
            "",
            "### Handoffs",
            f"- Remediation (item 736): {decision.action == 'propose_pr'}",
            "- Approval (item 897): required before anything is merged",
            f"- Owner: {decision.owner or 'unassigned'}",
        ]
    )
    return {
        "signature": entry.signature,
        "title": title,
        "done_means": done_means,
        "description": description,
        "target": decision.target,
        "owner": decision.owner,
        "action": decision.action,
        "score": score,
        "score_inputs": inputs,
        "evidence": list(entry.evidence),
        "paths": list(entry.paths),
        "finding": finding.to_json(),
        "created_at": now_iso(),
    }
