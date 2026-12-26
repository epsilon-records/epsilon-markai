# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
"""Budget-aware model router for Orca agents and workers.

The router owns model selection and budget enforcement only. The ledger and
the spending dashboard stay with items 741 and 742; see :mod:`model_router.budget`.
"""

__all__ = ["budget", "config", "decisions", "metrics", "policy"]
