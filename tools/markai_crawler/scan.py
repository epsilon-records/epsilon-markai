# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
"""Read every tracked text file and report whatever was left out."""

from dataclasses import dataclass

from markai_crawler.paths import looks_secret, path_problem
from markai_crawler.secretscan import find_secrets


@dataclass(frozen=True)
class Skipped:
    path: str
    reason: str
    bytes: int = 0


@dataclass
class Scan:
    commit: str
    tree: str
    files: dict[str, str]
    skipped: list[Skipped]
    # Mode of every tracked path, so edits cannot land on or below odd entries.
    modes: dict[str, str]


def _decode(data):
    if b"\0" in data:
        return None, "binary"
    try:
        return data.decode("utf-8"), None
    except UnicodeDecodeError:
        return None, "not-utf-8"


def scan_repository(repo, commit, limits):
    entries = repo.entries(commit)
    skipped, wanted = [], []
    total = 0
    for entry in entries:
        if entry.kind == "commit":
            reason = "submodule"
        elif entry.mode == "120000":
            reason = "symlink"
        elif path_problem(entry.path):
            reason = "unsafe-path"
        elif looks_secret(entry.path):
            reason = "secret-name"
        elif entry.size > limits.file_bytes:
            reason = "oversized"
        elif len(wanted) >= limits.files:
            reason = "file-limit"
        elif total + entry.size > limits.total_bytes:
            reason = "total-size-limit"
        else:
            wanted.append(entry)
            total += entry.size
            continue
        skipped.append(Skipped(entry.path, reason, entry.size))

    files = {}
    for entry, data in zip(wanted, repo.read_blobs(e.sha for e in wanted), strict=True):
        text, reason = _decode(data)
        if text is not None and find_secrets(text):
            text, reason = None, "secret-content"
        if text is None:
            skipped.append(Skipped(entry.path, reason, entry.size))
        else:
            files[entry.path] = text
    skipped.sort(key=lambda item: item.path)
    return Scan(
        commit, repo.tree_of(commit), files, skipped, {entry.path: entry.mode for entry in entries}
    )
