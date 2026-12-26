# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
"""The human approval gate, owned by item 897.

No change is proposed to a human, and nothing is handed to remediation, until a
person accepts. The gate is one method so that the single approval inbox (item
897) can replace the stub without the pipeline noticing.

Expected item 897 contract::

    request_approval(proposal: dict) -> {
        "approval_id": str,    # 897's id for the request
        "status": str,         # "pending", "approved" or "rejected"
        "url": str,            # link to the approval item
    }

:class:`StubApprovalGate` records the request in the store's outbox and returns
``pending``. :class:`OrcaItemApprovalGate` is the interim implementation: it
files one Orca item using the documented bot item command, and is explicitly a
stand-in for 897, not a second inbox. It never executes unless asked.
"""

import subprocess
from typing import Protocol, runtime_checkable


@runtime_checkable
class ApprovalGate(Protocol):
    def request_approval(self, proposal: dict) -> dict:
        """Put a proposal in the approval inbox and return its receipt."""


class StubApprovalGate:
    """Record the request without touching any inbox."""

    name = "stub"

    def __init__(self, store):
        self.store = store

    def request_approval(self, proposal: dict) -> dict:
        path = self.store.write_artifact(f"approval-{proposal['signature']}.json", proposal)
        return {
            "adapter": self.name,
            "status": "pending",
            "contract": "item 897 request_approval(proposal) -> {approval_id, status, url}",
            "request_path": str(path.relative_to(self.store.directory)),
        }


class OrcaItemApprovalGate:
    """Interim adapter: file one Orca item and wait for a person.

    This uses ``orca bot item add`` exactly as the Orca items guide documents.
    It is a temporary stand-in for item 897 and must be deleted once 897 exposes
    ``request_approval``. Pass ``execute=True`` to run it; the default builds
    the command and returns it without running.
    """

    name = "orca_item"

    def __init__(self, store, execute=False, runner=None):
        self.store = store
        self.execute = execute
        self.runner = runner or _run

    def request_approval(self, proposal: dict) -> dict:
        command = [
            "orca",
            "bot",
            "item",
            "add",
            "--title",
            proposal["title"],
            "--done-means",
            proposal["done_means"],
            "--description",
            proposal["description"],
        ]
        path = self.store.write_artifact(f"approval-{proposal['signature']}.json", proposal)
        receipt = {
            "adapter": self.name,
            "status": "pending",
            "contract": "item 897 request_approval(proposal) -> {approval_id, status, url}",
            "request_path": str(path.relative_to(self.store.directory)),
            "command": command,
        }
        if self.execute:
            receipt["output"] = self.runner(command)
        return receipt


def _run(command):
    result = subprocess.run(  # noqa: S603 - no shell, and the list is built here.
        command, capture_output=True, text=True, check=False, timeout=60
    )
    if result.returncode:
        return f"failed: {result.stderr.strip()[-300:]}"
    return result.stdout.strip()


def build_approval_gate(name, store, execute=False):
    """Build the configured approval gate."""
    if name == "stub":
        return StubApprovalGate(store)
    if name == "orca_item":
        return OrcaItemApprovalGate(store, execute=execute)
    raise ValueError(f"unknown approval adapter: {name}")
