# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
"""The remediation handoff, owned by item 736.

``tools/rsi`` never drafts or opens a pull request itself. It builds a
:class:`Finding` - the signature, the target, the evidence, the score inputs
and the drafted fix with its blast radius and rollback - and hands it to the
automated remediation orchestrator.

Expected item 736 contract (narrow, so it can be replaced without touching the
pipeline)::

    submit_finding(finding: Finding) -> {
        "finding_id": str,     # 736's own id for the finding
        "status": str,         # "accepted", "duplicate" or "rejected"
        "url": str,            # link to the 736 finding or its worker
    }

Until that exists, :class:`StubRemediation` records the exact call and writes
the finding to the store's outbox so a reviewer can read it. It opens nothing
and starts no worker.
"""

from dataclasses import asdict, dataclass, field
from typing import Protocol, runtime_checkable


@dataclass
class Finding:
    """What the pipeline hands to remediation. No secrets, no tokens."""

    signature: str
    source: str
    target: str
    owner: str
    summary: str
    message: str
    evidence: list = field(default_factory=list)
    paths: list = field(default_factory=list)
    score: float = 0.0
    score_inputs: dict = field(default_factory=dict)
    proposed_fix: str = ""
    blast_radius: str = ""
    rollback: str = ""
    created_at: str = ""

    def to_json(self):
        return asdict(self)


@runtime_checkable
class RemediationAdapter(Protocol):
    """One method, so item 736 can replace the stub wholesale."""

    def submit_finding(self, finding: Finding) -> dict:
        """Hand a finding to remediation and return its receipt."""


class StubRemediation:
    """A no-op adapter that documents the item 736 call.

    It writes the finding to ``<store>/outbox/remediation-<signature>.json`` and
    returns a receipt saying it was stubbed. It never opens a pull request.
    """

    name = "stub"

    def __init__(self, store):
        self.store = store

    def submit_finding(self, finding: Finding) -> dict:
        path = self.store.write_artifact(f"remediation-{finding.signature}.json", finding.to_json())
        return {
            "adapter": self.name,
            "status": "stubbed",
            "contract": "item 736 submit_finding(finding) -> {finding_id, status, url}",
            "finding_path": str(path.relative_to(self.store.directory)),
            "opened_pull_request": False,
        }


def build_remediation_adapter(name, store):
    """Build the configured remediation adapter."""
    if name == "stub":
        return StubRemediation(store)
    raise ValueError(f"unknown remediation adapter: {name}")
