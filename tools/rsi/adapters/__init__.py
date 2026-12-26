# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
"""Ingest adapters. Each emits normalized events and reads only."""

from rsi.adapters.base import Adapter, CommandError, CommandRunner, SubprocessRunner
from rsi.adapters.github_actions import GitHubActionsAdapter
from rsi.adapters.orca_agents import OrcaAgentsAdapter

__all__ = [
    "Adapter",
    "CommandError",
    "CommandRunner",
    "GitHubActionsAdapter",
    "OrcaAgentsAdapter",
    "SubprocessRunner",
]


def build_adapters(config, runner):
    """Build every enabled adapter for a run."""
    adapters = []
    if config.github.enabled and config.github.repos:
        adapters.append(GitHubActionsAdapter(runner))
    if config.orca.enabled:
        adapters.append(OrcaAgentsAdapter(runner))
    return adapters
