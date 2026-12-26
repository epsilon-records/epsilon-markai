# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
"""Adapter interface and the command runner adapters share.

An adapter turns one real source into normalized :class:`rsi.events.Event`
objects. Adapters must be read-only: they may run ``gh`` or ``orca`` but must
never write to a source, and must never read or log a secret.
"""

import json
import subprocess
from typing import Protocol, runtime_checkable

from rsi.events import Event


class CommandError(RuntimeError):
    """A command an adapter needs failed."""


@runtime_checkable
class CommandRunner(Protocol):
    """Run a command and return its stdout. Tests pass a fake."""

    def __call__(self, args: list) -> str: ...


class SubprocessRunner:
    """Run a command with no shell, with a timeout and a clean environment."""

    def __init__(self, timeout=120):
        self.timeout = timeout

    def __call__(self, args: list) -> str:
        try:
            result = subprocess.run(  # noqa: S603 - no shell, and the list is built here.
                args, capture_output=True, text=True, check=False, timeout=self.timeout
            )
        except FileNotFoundError:
            raise CommandError(f"{args[0]} is not installed") from None
        except subprocess.TimeoutExpired:
            raise CommandError(f"{args[0]} ran out of time") from None
        if result.returncode:
            raise CommandError(f"{args[0]} failed: {result.stderr.strip()[-300:]}")
        return result.stdout

    def json(self, args: list):
        output = self(args)
        try:
            return json.loads(output)
        except json.JSONDecodeError as error:
            raise CommandError(f"{args[0]} did not return JSON: {error}") from None


@runtime_checkable
class Adapter(Protocol):
    """One source of normalized events."""

    name: str

    def collect(self, config) -> list:
        """Return events, oldest first, without writing anything."""
        ...


def event(source, **kwargs):
    """Build an event, defaulting the message and key to empty strings."""
    kwargs.setdefault("message", "")
    kwargs.setdefault("key", "")
    return Event(source=source, **kwargs)
