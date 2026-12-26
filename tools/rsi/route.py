# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
"""Map a scored entry to a target repository, an owner and an action.

Routing is a short, ordered list of rules in the config. The first rule that
matches wins, and a built-in fallback keeps an unmatched entry visible instead
of dropping it. The action decides the handoff, never the merge:

* ``propose_pr`` - hand the finding to the remediation orchestrator (item 736)
  to draft the smallest fix, then to the approval gate (item 897).
* ``orca_item`` - file or attach a single Orca item and put it in the approval
  inbox; no remediation worker is started.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Decision:
    action: str
    target: str
    owner: str
    reason: str
    matched: str
    proposed_fix: str = ""
    blast_radius: str = ""
    rollback: str = ""


DEFAULT_ROLLBACK = (
    "Nothing is merged. Close the draft pull request without merging and delete its "
    "branch; the target repository's main branch is never written."
)


def route_entry(entry, config):
    """Return the :class:`Decision` for one entry."""
    for index, rule in enumerate(config.routes):
        if rule.matches(entry):
            return Decision(
                action=rule.action,
                target=rule.target or entry.repo,
                owner=rule.owner or config.integrations.owner,
                reason=rule.reason or f"matched route #{index}",
                matched=f"route[{index}]",
                proposed_fix=rule.proposed_fix,
                blast_radius=rule.blast_radius,
                rollback=rule.rollback or DEFAULT_ROLLBACK,
            )
    return Decision(
        action="orca_item",
        target=entry.repo,
        owner=config.integrations.owner,
        reason="no route matched; file an item for triage",
        matched="fallback",
        rollback=DEFAULT_ROLLBACK,
    )


def route_entries(entries, config):
    """Route every entry, preserving the given order."""
    return [(entry, route_entry(entry, config)) for entry in entries]
