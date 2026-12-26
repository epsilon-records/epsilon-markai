# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
"""Private on-disk state, the run lock and storage limits."""

import fcntl
import json
import os
import shutil
import tempfile
from contextlib import contextmanager
from pathlib import Path


class Locked(RuntimeError):
    """Another run holds the lock."""


def slug(repository):
    return repository.lower().replace("/", "__")


def write_private(path, text):
    """Replace a file atomically, readable by its owner only."""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
    try:
        with os.fdopen(handle, "w", encoding="utf-8", errors="backslashreplace") as out:
            out.write(text)
            out.flush()
            os.fsync(out.fileno())
        Path(temporary).replace(path)
    except BaseException:
        Path(temporary).unlink()
        raise


@contextmanager
def run_lock(state_dir):
    state_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (state_dir / "lock").open("a") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Locked("another run is in progress") from None
        yield


class FileStore:
    """Keep each repository's state as a JSON file. Any object with these two
    methods can replace it."""

    def __init__(self, directory):
        self.directory = directory

    def load(self, repository):
        try:
            return json.loads((self.directory / f"{slug(repository)}.json").read_text("utf-8"))
        except FileNotFoundError:
            return {}

    def save(self, repository, data):
        write_private(
            self.directory / f"{slug(repository)}.json", json.dumps(data, indent=2) + "\n"
        )


class RepositoryState:
    """What the crawler remembers about one repository.

    processed: keys of (tree, settings) pairs that need no further AI work.
    failures: failed attempts by the same key.
    pushed: commits this crawler created, newest last.
    """

    def __init__(self, store, repository):
        self._store, self._repository = store, repository
        data = store.load(repository)
        self.processed = list(data.get("processed", []))
        self.failures = dict(data.get("failures", {}))
        self.pushed = list(data.get("pushed", []))

    def save(self):
        self._store.save(
            self._repository,
            {
                "processed": self.processed[-20:],
                "failures": self.failures,
                "pushed": self.pushed[-50:],
            },
        )

    def finish(self, *keys):
        for key in keys:
            if key in self.processed:
                self.processed.remove(key)
            self.processed.append(key)
        self.failures = {}
        self.save()

    def fail(self, key):
        # Failures of older repository states no longer matter.
        self.failures = {key: self.failures.get(key, 0) + 1}
        self.save()


def check_free_space(state_dir, minimum):
    if shutil.disk_usage(state_dir).free < minimum:
        raise RuntimeError("free disk space is below storage.min_free_bytes")


def prune_reports(state_dir, keep):
    reports = state_dir / "reports"
    if reports.is_dir():
        for old in sorted(p for p in reports.iterdir() if p.is_dir())[:-keep]:
            shutil.rmtree(old)


def prune_caches(state_dir, repositories):
    """Drop caches of repositories that left the configuration."""
    keep = {f"{slug(name)}.git" for name in repositories}
    cache = state_dir / "cache"
    if cache.is_dir():
        for path in cache.iterdir():
            if path.is_dir() and path.name.endswith(".git") and path.name not in keep:
                shutil.rmtree(path)
