# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
"""GitHub access through the gh command. Only publish.py calls the write methods."""

import json
import subprocess
from dataclasses import dataclass


class GitHubError(RuntimeError):
    pass


@dataclass(frozen=True)
class PullRequest:
    number: int
    branch: str
    head: str
    url: str


class GitHub:
    def __init__(self, env, deadline=lambda: 120):
        self._env = env
        self._deadline = deadline

    def _run(self, *args, stdin=None):
        try:
            result = subprocess.run(  # noqa: S603 - no shell, and gh gets each argument as is.
                ["gh", *args],  # noqa: S607 - gh has no fixed path, so PATH finds it.
                input=stdin,
                capture_output=True,
                text=True,
                check=False,
                cwd="/",
                env={**self._env, "GH_PROMPT_DISABLED": "1", "GH_NO_UPDATE_NOTIFIER": "1"},
                timeout=max(1, min(120, self._deadline())),
            )
        except subprocess.TimeoutExpired:
            raise GitHubError(f"gh {args[0]} ran out of time") from None
        if result.returncode:
            raise GitHubError(f"gh {args[0]} failed: {result.stderr.strip()[-500:]}")
        return result.stdout

    def default_branch(self, repository):
        return json.loads(self._run("api", f"repos/{repository}"))["default_branch"]

    def open_pull_requests(self, repository, base, prefix):
        """Open pull requests from this repository's own crawler branches."""
        rows = json.loads(
            self._run(
                "pr",
                "list",
                "-R",
                repository,
                "--state",
                "open",
                "--base",
                base,
                "--limit",
                "1000",
                "--json",
                "number,headRefName,headRefOid,isCrossRepository,url",
            )
        )
        return sorted(
            (
                PullRequest(r["number"], r["headRefName"], r["headRefOid"], r["url"])
                for r in rows
                if not r["isCrossRepository"] and r["headRefName"].startswith(prefix + "/")
            ),
            key=lambda pull: pull.number,
        )

    def create_pull_request(self, repository, base, branch, title, body):
        return self._run(
            "pr",
            "create",
            "-R",
            repository,
            "--base",
            base,
            "--head",
            branch,
            "--title",
            title,
            "--body-file",
            "-",
            stdin=body,
        ).strip()

    def update_pull_request(self, repository, number, body):
        self._run("pr", "edit", str(number), "-R", repository, "--body-file", "-", stdin=body)
