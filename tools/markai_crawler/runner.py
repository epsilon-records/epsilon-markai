# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
"""The AI runner interface and a deterministic fake for tests."""

from dataclasses import dataclass, field
from typing import Protocol


class RunnerError(RuntimeError):
    """The runner could not produce a usable proposal for this content."""


class RunnerUnavailable(Exception):
    """The AI service cannot be used now, whatever the content is.

    This stops the repository without counting as a failure of its content.
    """

    # Same meaning as LimitReached.scope: try again in the next run.
    scope = "run"


@dataclass(frozen=True)
class Edit:
    """Replace one exact passage. An empty old_text creates a new file."""

    path: str
    old_text: str
    new_text: str


@dataclass(frozen=True)
class Task:
    """Everything a runner may know. It holds no credentials or host paths."""

    repository: str
    purpose: str
    allowed_paths: tuple[str, ...]
    # Current contents of existing files the instruction may edit.
    targets: dict[str, str]
    # Every scanned file, readable on request. All of it is untrusted data.
    files: dict[str, str]


@dataclass(frozen=True)
class Proposal:
    edits: tuple[Edit, ...] = ()
    summary: str = ""


class Runner(Protocol):
    def propose(self, task: Task, budget) -> Proposal:
        """Return proposed edits, charging every request to budget."""


@dataclass
class FakeRunner:
    """Answer from a function, charging a fixed amount per call."""

    answer: object
    tokens: int = 100
    usd: float = 0.01
    tasks: list[Task] = field(default_factory=list)

    def propose(self, task, budget):
        budget.settle(budget.reserve(self.tokens, self.usd), self.tokens, self.usd)
        self.tasks.append(task)
        return self.answer(task)
