# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
"""Find instructions with ma.parser and resolve includes inside one repository."""

import hashlib
import json
import logging
import posixpath
from contextlib import contextmanager
from dataclasses import dataclass, field

from ma.parser import locate_directives
from markai_crawler.paths import matches, path_problem, protected_problem

BLOCKS = ("setup", "cmd")


@dataclass(frozen=True)
class Instruction:
    command: str
    attributes: dict
    path: str
    line: int
    commit: str
    included_from: str | None = None
    # 0 for the default branch itself, else the pass whose edit produced it.
    edited_in_pass: int = 0

    @property
    def location(self):
        return f"{self.path}:{self.line}"

    @property
    def locked(self):
        return _flag(self.attributes, "locked", "lock")

    @property
    def key(self):
        """Identity that survives the instruction moving to another line."""
        body = json.dumps([self.path, self.command, self.attributes], sort_keys=True)
        return hashlib.sha256(body.encode()).hexdigest()


@dataclass
class Resolution:
    instructions: list[Instruction] = field(default_factory=list)
    problems: list[dict] = field(default_factory=list)
    # Directives in files outside instruction_globs. Reported, never active.
    outside: list[dict] = field(default_factory=list)


def _flag(attributes, *names):
    return any(attributes.get(name) == "true" for name in names)


def split_lines(text):
    """Split like Python's text files do, unlike str.splitlines."""
    return text.replace("\r\n", "\n").replace("\r", "\n").split("\n")


@contextmanager
def _parser_warnings():
    """Collect the parser's root-logger warnings instead of printing them."""
    messages = []

    class Collect(logging.Filter):
        def filter(self, record):
            if record.levelno == logging.WARNING and record.module == "parser":
                messages.append(record.getMessage())
                return False
            return True

    root, collector = logging.getLogger(), Collect()
    root.addFilter(collector)
    try:
        yield messages
    finally:
        root.removeFilter(collector)


def parse_text(text):
    """Return located directives and parser warnings for one document."""
    if "@ai:" not in text:
        return [], []
    with _parser_warnings() as messages:
        located, _ = locate_directives(split_lines(text))
    return located, messages


def resolve(files, commit, repository, limits, edited=None):
    """Collect instructions from files, following includes to tracked files only."""
    edited = edited or {}
    result = Resolution()
    parsed, seen, heights = {}, set(), {}
    includes = 0
    full = False

    def problem(path, line, kind, detail=""):
        result.problems.append({"path": path, "line": line, "kind": kind, "detail": detail})

    def document(path):
        if path not in parsed:
            parsed[path] = parse_text(files[path])
            for message in parsed[path][1]:
                where, _, detail = message.partition(": ")
                problem(path, int(where.removeprefix("Line ")), "not-an-instruction", detail)
        return parsed[path][0]

    def visit(path, stack, origin):
        """Return the longest include chain below path."""
        nonlocal includes, full
        height = 0
        for kind, item, line, _ in document(path):
            if kind != "instruction":
                continue
            if item["command"] == "include":
                target = item["attributes"]["include"]
                includes += 1
                if includes > limits.includes:
                    problem(path, line, "include-count", target)
                    continue
                resolved = posixpath.normpath(posixpath.join(posixpath.dirname(path), target))
                if target.startswith("/") or path_problem(resolved):
                    problem(path, line, "include-outside-repository", target)
                elif resolved not in files or matches(resolved, repository.exclude_globs):
                    problem(path, line, "include-missing-or-skipped", target)
                elif resolved in stack:
                    problem(path, line, "include-cycle", target)
                elif len(stack) + heights.get(resolved, 0) > limits.include_depth:
                    problem(path, line, "include-depth", target)
                else:
                    if resolved not in heights:
                        visit(resolved, (*stack, resolved), f"{path}:{line}")
                    height = max(height, 1 + heights[resolved])
            elif (path, line) not in seen:
                seen.add((path, line))
                if len(result.instructions) >= limits.instructions:
                    if not full:
                        problem(path, line, "instruction-count")
                    full = True
                    continue
                result.instructions.append(
                    Instruction(
                        item["command"],
                        item["attributes"],
                        path,
                        line,
                        commit,
                        origin,
                        edited.get(path, 0),
                    )
                )
        heights[path] = height
        return height

    roots = [
        p
        for p in sorted(files)
        if matches(p, repository.instruction_globs) and not matches(p, repository.exclude_globs)
    ]
    for path in roots:
        if path not in heights:
            visit(path, (path,), None)
    for path in sorted(set(files) - set(parsed)):
        for kind, item, line, _ in parse_text(files[path])[0]:
            if kind == "instruction":
                result.outside.append({"path": path, "line": line, "command": item["command"]})

    # Priority instructions go first, in document order, as in ma.core.
    result.instructions.sort(
        key=lambda i: i.attributes.get("preempt", i.attributes.get("prio")) != "true"
    )
    return result


@dataclass(frozen=True)
class UpdateDocs:
    """A validated /update_docs call."""

    instruction: Instruction
    paths: tuple[str, ...]
    purpose: str

    def allows(self, path, repository):
        """Explain why this call may not write path, or return None."""
        return (
            path_problem(path)
            or protected_problem(path)
            or (
                None
                if matches(path, repository.doc_globs)
                and not matches(path, repository.exclude_globs)
                else "outside the configured documentation paths"
            )
            or (None if matches(path, self.paths) else "outside the instruction's paths")
        )


def plan(instruction, repository):
    """Return (UpdateDocs, None) for an instruction to run, else (None, reason)."""
    if instruction.command in BLOCKS or instruction.command not in repository.allowed_commands:
        return None, "command is not on the allowlist"
    attributes = instruction.attributes
    if "ring0" in (attributes.get("security"), attributes.get("sec")):
        return None, 'security="ring0" needs a person'
    unknown = set(attributes) - {
        "paths",
        "purpose",
        "locked",
        "lock",
        "prio",
        "preempt",
        "sec",
        "security",
    }
    if unknown:
        return None, f"unknown attribute: {', '.join(sorted(unknown))}"
    patterns = tuple(p.strip() for p in attributes.get("paths", "").split(",") if p.strip())
    purpose = " ".join(attributes.get("purpose", "").split())
    if not patterns or not purpose:
        return None, "paths and purpose are required"
    if len(patterns) > 50 or len(purpose) > 2000:
        return None, "paths or purpose is too long"
    for pattern in patterns:
        if problem := path_problem(pattern):
            return None, f"unsafe path pattern: {problem}"
    return UpdateDocs(instruction, patterns, purpose), None


def locked_directives(text):
    """Return locked definitions and calls as (parsed, exact source) pairs."""
    lines = split_lines(text)
    return [
        (kind, json.dumps(item, sort_keys=True), "\n".join(lines[first - 1 : last]))
        for kind, item, first, last in parse_text(text)[0]
        if _flag(item["attributes"], "locked", "lock")
    ]
