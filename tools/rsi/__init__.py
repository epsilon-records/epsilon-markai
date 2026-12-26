# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
"""RSI self-improvement inbox.

Ingest failures from real sources, normalize and dedupe them into one entry per
signature, score each entry transparently, and route it to a target and an
action. Nothing here opens a pull request or merges anything: remediation is
delegated to the automated remediation orchestrator (item 736) and the human
approval gate to the single approval inbox (item 897), both behind small
interfaces in :mod:`rsi.integrations`.
"""

__all__ = ["__version__"]

__version__ = "0.1.0"
