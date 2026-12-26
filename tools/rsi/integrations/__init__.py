# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
"""Handoffs to the systems that own remediation and approval.

``tools/rsi`` owns ingestion, normalization, dedupe, scoring and routing. It
owns no remediation and no approval. Both are small interfaces here so the
pipeline never grows its own finding/fix path and the eventual item 736 and
item 897 integrations can be swapped in without touching the pipeline.
"""

from rsi.integrations.approval import (
    ApprovalGate,
    OrcaItemApprovalGate,
    StubApprovalGate,
    build_approval_gate,
)
from rsi.integrations.remediation import (
    Finding,
    RemediationAdapter,
    StubRemediation,
    build_remediation_adapter,
)

__all__ = [
    "ApprovalGate",
    "Finding",
    "OrcaItemApprovalGate",
    "RemediationAdapter",
    "StubApprovalGate",
    "StubRemediation",
    "build_approval_gate",
    "build_remediation_adapter",
]
