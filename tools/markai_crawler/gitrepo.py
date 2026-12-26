# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
"""A private bare cache of one repository. Nothing is ever checked out.

Working only with git objects means hooks, filters, attributes, submodules and
symlinks in the crawled repository have nothing to act on.
"""

import contextlib
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

BASE_REF = "refs/crawler/base"
IDENTITY = ("MarkAI Crawler", "markai-crawler@users.noreply.github.com")
_SAFE = (
    "-c",
    "core.hooksPath=/dev/null",
    "-c",
    "core.fsmonitor=false",
    "-c",
    "protocol.allow=never",
    "-c",
    "protocol.https.allow=always",
    "-c",
    "http.followRedirects=initial",
    "-c",
    "submodule.recurse=false",
    "-c",
    "fetch.recurseSubmodules=false",
    "-c",
    "gc.auto=0",
    "-c",
    "maintenance.auto=false",
    "-c",
    "commit.gpgSign=false",
    "-c",
    "push.gpgSign=false",
    "-c",
    "core.packedGitLimit=128m",
    "-c",
    "pack.threads=1",
    "-c",
    "pack.windowMemory=64m",
    # An empty helper clears any configured one before the single allowed helper.
    "-c",
    "credential.helper=",
    "-c",
    "credential.helper=!gh auth git-credential",
)


class GitError(RuntimeError):
    pass


@dataclass(frozen=True)
class Entry:
    path: str
    mode: str
    kind: str
    sha: str
    size: int


def directory_bytes(path):
    total = 0
    for root, _, names in os.walk(path):
        for name in names:
            with contextlib.suppress(OSError):
                total += Path(root, name).lstat().st_size
    return total


class GitRepo:
    def __init__(self, cache_dir, url, env, deadline=lambda: 600, extra_config=()):
        self.path = Path(cache_dir)
        self.url = url
        self._env = env
        self._deadline = deadline
        self._extra = tuple(extra_config)

    def run(self, *args, stdin=None, env=None, check=True):
        command = ["git", *_SAFE, *self._extra, f"--git-dir={self.path}", *args]
        try:
            result = subprocess.run(  # noqa: S603 - no shell, and git gets each argument as is.
                command,
                input=stdin,
                capture_output=True,
                check=False,
                cwd="/",
                env={
                    **self._env,
                    "GIT_CONFIG_NOSYSTEM": "1",
                    "GIT_CONFIG_GLOBAL": "/dev/null",
                    "GIT_TERMINAL_PROMPT": "0",
                    "GIT_ATTR_NOSYSTEM": "1",
                    **(env or {}),
                },
                timeout=max(1, self._deadline()),
            )
        except subprocess.TimeoutExpired:
            raise GitError(f"git {args[0]} ran out of time") from None
        if check and result.returncode:
            message = result.stderr.decode("utf-8", "replace").strip()[-500:]
            raise GitError(f"git {args[0]} failed: {message}")
        return result.stdout if check else result

    def fetch(self, branch, max_bytes):
        """Bring the cache to the branch tip and return its commit."""
        for _ in range(2):
            if not (self.path / "HEAD").exists():
                shutil.rmtree(self.path, ignore_errors=True)
                self.path.mkdir(parents=True, mode=0o700)
                # The template would otherwise install sample hooks.
                self.run("init", "--quiet", "--bare", "--template=")
            self.run(
                "fetch",
                "--quiet",
                "--no-tags",
                "--no-write-fetch-head",
                "--depth=1",
                "--no-recurse-submodules",
                self.url,
                f"+refs/heads/{branch}:{BASE_REF}",
            )
            if directory_bytes(self.path) <= max_bytes:
                return self.run("rev-parse", "--verify", f"{BASE_REF}^{{commit}}").decode().strip()
            # Superseded shallow history piles up, so start over once.
            shutil.rmtree(self.path)
        raise GitError("repository is larger than storage.cache_bytes")

    def tree_of(self, commit):
        return self.run("rev-parse", "--verify", f"{commit}^{{tree}}").decode().strip()

    def entries(self, commit):
        output = self.run("ls-tree", "-r", "-z", "--long", "--full-tree", commit)
        entries = []
        for record in output.split(b"\0"):
            if record:
                meta, path = record.split(b"\t", 1)
                mode, kind, sha, size = meta.decode().split()
                entries.append(
                    Entry(
                        path.decode("utf-8", "surrogateescape"),
                        mode,
                        kind,
                        sha,
                        0 if size == "-" else int(size),
                    )
                )
        return entries

    def read_blobs(self, shas):
        """Yield blob contents in order, in batches that bound memory."""
        shas = list(shas)
        for start in range(0, len(shas), 200):
            batch = shas[start : start + 200]
            output = self.run(
                "cat-file", "--batch", stdin="".join(s + "\n" for s in batch).encode()
            )
            offset = 0
            for sha in batch:
                end = output.index(b"\n", offset)
                found, kind, size = output[offset:end].decode().split()
                if found != sha or kind != "blob":
                    raise GitError("unexpected object from git cat-file")
                yield output[end + 1 : end + 1 + int(size)]
                offset = end + 2 + int(size)

    def commit_files(self, base, files, message):
        """Commit new contents on top of base without a working tree."""
        with tempfile.TemporaryDirectory(dir=self.path) as scratch:
            env = {"GIT_INDEX_FILE": str(Path(scratch) / "index")}
            self.run("read-tree", base, env=env)
            for path, text in sorted(files.items()):
                blob = (
                    self.run("hash-object", "-w", "--stdin", stdin=text.encode("utf-8"))
                    .decode()
                    .strip()
                )
                self.run("update-index", "--add", "--cacheinfo", f"100644,{blob},{path}", env=env)
            tree = self.run("write-tree", env=env).decode().strip()
        name, email = IDENTITY
        who = {
            "GIT_AUTHOR_NAME": name,
            "GIT_AUTHOR_EMAIL": email,
            "GIT_COMMITTER_NAME": name,
            "GIT_COMMITTER_EMAIL": email,
        }
        return (
            self.run("commit-tree", tree, "-p", base, stdin=message.encode("utf-8"), env=who)
            .decode()
            .strip()
        )

    def changes(self, base, commit):
        """Return (old_mode, new_mode, status, path) for every changed path."""
        output = self.run("diff-tree", "-r", "-z", "--no-renames", "--no-commit-id", base, commit)
        parts = output.split(b"\0")
        changed = []
        # The output ends with a NUL, which leaves one empty part without a partner.
        for meta, path in zip(parts[::2], parts[1::2], strict=False):
            old_mode, new_mode, _, _, status = meta.decode().lstrip(":").split()
            changed.append((old_mode, new_mode, status, path.decode("utf-8", "surrogateescape")))
        return changed

    def remote_head(self, branch):
        ref = f"refs/heads/{branch}"
        for line in self.run("ls-remote", self.url, ref).decode().splitlines():
            sha, name = line.split("\t")
            if name == ref:
                return sha
        return None

    def push(self, commit, branch, expected):
        """Update the branch only if the remote still has the expected commit."""
        ref = f"refs/heads/{branch}"
        self.run(
            "push",
            "--quiet",
            "--no-verify",
            "--recurse-submodules=no",
            f"--force-with-lease={ref}:{expected or ''}",
            self.url,
            f"{commit}:{ref}",
        )
