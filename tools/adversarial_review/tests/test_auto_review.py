# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
import json
import os
import re
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import auto_review as auto

REPO = "example-org/teapot"
OLD, NEW = "a" * 40, "b" * 40
DAY = 24 * 3600


def finding(**changes):
    base = {"file": "code/kettle.py", "line": 7, "severity": "serious", "check": "Line 7 shows it."}
    return base | {"title": "Boils dry", "failure": "No water check.", "evidence": "x"} | changes


def saved(findings=(), dropped=()):
    sessions = {"find": {"tokens": 1200}, "check": {"tokens": 34}}
    kept = {"findings": list(findings), "dropped": list(dropped)}
    return {"commit": OLD, "sessions": sessions} | kept


class World:
    """A pretend GitHub and reviewer."""

    def __init__(self):
        self.pulls, self.comments, self.calls = [], [], []
        self.repo = {"private": True, "visibility": "private"}
        self.result, self.error = saved(), ""
        self.lose_answer = False

    def pull(self, number=1, commit=OLD, ready=60, **changes):
        def date(offset):
            return datetime.fromtimestamp(time.time() + offset, UTC).isoformat()

        events = changes.pop("ready_event", None)
        nodes = [] if events is None else [{"createdAt": date(events)}]
        pull = {"number": number, "headRefOid": commit, "baseRefOid": "c" * 40, "isDraft": False}
        pull |= {"createdAt": date(ready), "author": {"__typename": "User"}, "state": "open"}
        self.pulls.append(pull | {"timelineItems": {"nodes": nodes}} | changes)

    def github(self, *arguments, body=None, pages=False):
        path = arguments[0]
        self.calls.append((path, body))
        if path == "graphql":
            pulls = {"nodes": self.pulls}
            private = self.repo and self.repo["private"]
            return [{"data": {"repository": {"isPrivate": private, "pullRequests": pulls}}}]
        if path == "user":
            return {"login": "me"}
        if path == f"repos/{REPO}":
            if not self.repo:
                raise auto.Stop("GitHub did not answer as expected")
            return self.repo
        if body:
            assert path == f"repos/{REPO}/issues/1/comments"
            comment = {"user": {"login": "me"}, "html_url": "https://example.com/c"} | body
            self.comments.append(comment)
            if self.lose_answer:
                raise auto.Stop("GitHub did not answer as expected")
            return comment
        if "comments" in path:
            return [self.comments]
        pull = self.pulls[0]
        return {"state": pull["state"], "head": {"sha": pull["headRefOid"]}}

    def reviewer(self, command, _lock):
        assert auto.read_ledger()[-1]["event"] == "start", "written before the first session"
        if not self.error:
            result = self.result | {"commit": command[4]}
            Path(command[-1]).write_text(json.dumps(result))
        return int(bool(self.error)), self.error


@pytest.fixture
def world(tmp_path, monkeypatch):
    world = World()
    monkeypatch.setenv("ADVERSARIAL_REVIEW_STATE", str(tmp_path))
    monkeypatch.setattr(auto, "github", world.github)
    monkeypatch.setattr(auto.review, "busy", lambda: False)
    monkeypatch.setattr(auto, "run_reviewer", world.reviewer)
    listed = tmp_path / "repositories.txt"
    listed.write_text(f"{REPO}\n")
    listed.chmod(0o600)
    auto.setup()
    return world


def spend(count, ago=0, number=900):
    """Add finished reviews of other pull requests to the ledger."""
    lines = []
    for place in range(count):
        at, key = time.time() - ago, f"{ago}-{place}"
        start = {"event": "start", "repo": REPO, "number": number + place, "commit": OLD}
        lines.append(start | {"at": at, "id": key})
        lines.append({"event": "reviewed", "at": at, "id": key, "serious": 0, "tokens": 1})
        lines.append({"event": "closed", "at": at, "id": key, "outcome": "posted"})
    with (auto.state_folder() / "ledger.jsonl").open("a") as file:
        file.writelines(json.dumps(line) + "\n" for line in lines)


def starts():
    return len(auto.of(auto.read_ledger(), "start"))


def test_one_review_makes_one_comment(world):
    world.pull()
    assert auto.pending() == f"ready to review {REPO}#1"
    assert auto.run() == "posted: https://example.com/c"
    assert len(world.comments) == 1
    with pytest.raises(auto.Stop, match="no pull request is waiting"):
        auto.run()
    assert "1 of 50 reviews, 1,234 tokens" in auto.status()


# --- The limit and the ledger


def test_the_limit_of_50_in_7_days(world):
    world.pull()
    spend(20, ago=7 * DAY + 60)
    spend(49, ago=7 * DAY - 60)
    auto.run()
    assert len(auto.used(auto.read_ledger())) == 50
    world.pull(2)
    for command in (auto.pending, auto.run):
        with pytest.raises(auto.Stop, match="limit of 50"):
            command()


def test_reviews_older_than_7_days_do_not_count(world):
    world.pull()
    spend(50, ago=7 * DAY + 60)
    assert auto.pending()


def test_a_crash_after_the_ledger_entry_counts(world, monkeypatch):
    world.pull()

    def killed(*_, **__):
        raise KeyboardInterrupt

    monkeypatch.setattr(auto, "run_reviewer", killed)
    with pytest.raises(KeyboardInterrupt):
        auto.run()
    assert len(auto.used(auto.read_ledger())) == 1


@pytest.mark.parametrize("name", ["ledger.jsonl", "repositories.txt"])
@pytest.mark.parametrize("damage", ["missing", "empty", "cut off", "readable", "nonsense"])
def test_missing_or_damaged_files_stop_everything(world, name, damage):
    world.pull()
    path = auto.state_folder() / name
    if damage == "missing":
        path.unlink()
    elif damage == "readable":
        path.chmod(0o644)
    else:
        text = {"empty": "", "cut off": path.read_text()[:-5], "nonsense": "[1] {}\n"}[damage]
        path.write_text("example-org" if damage == "cut off" and "txt" in name else text)
    for command in (auto.pending, auto.run, auto.status, auto.setup):
        with pytest.raises(auto.Stop):
            command()
    assert not world.comments


@pytest.mark.parametrize("setting", ["", "reviews", "./reviews", "~/reviews"])
def test_a_state_folder_that_is_not_absolute_stops_everything(
    world, monkeypatch, tmp_path, setting
):
    world.pull()
    monkeypatch.chdir(tmp_path)
    before = sorted(tmp_path.rglob("*"))
    monkeypatch.setenv("ADVERSARIAL_REVIEW_STATE", setting)
    for command in (auto.pending, auto.run, auto.status, auto.setup):
        with pytest.raises(auto.Stop, match="absolute path"):
            command()
    assert sorted(tmp_path.rglob("*")) == before


def test_the_state_folder_has_a_neutral_default(monkeypatch):
    monkeypatch.delenv("ADVERSARIAL_REVIEW_STATE", raising=False)
    assert auto.state_folder() == Path.home() / ".local/state/adversarial-review"


def test_a_ledger_line_without_its_start_is_damage(world):
    auto.record("reviewed", id="unknown", serious=0, tokens=1)
    with pytest.raises(auto.Stop, match="damaged"):
        auto.pending()


def test_the_private_files_have_mode_600(world):
    assert (auto.state_folder() / "ledger.jsonl").stat().st_mode & 0o777 == 0o600


# --- Which pull requests


@pytest.mark.parametrize(
    "change",
    [
        {"isDraft": True},
        {"author": {"__typename": "Bot"}},
        {"author": None},
        {"ready": -60},
        {"ready": -90, "ready_event": -60},
    ],
)
def test_drafts_bots_and_older_pull_requests_do_not_wait(world, change):
    world.pull(**change)
    with pytest.raises(auto.Stop, match="no pull request is waiting"):
        auto.run()
    assert not starts()


def test_the_longest_ready_goes_first(world):
    world.pull(1, ready=90)
    world.pull(2, ready=-900, ready_event=30)
    assert auto.pending() == f"ready to review {REPO}#2"


def test_an_older_pull_request_can_be_named(world):
    world.pull(ready=-60)
    auto.run(f"{REPO}#1")
    assert len(world.comments) == 1
    with pytest.raises(auto.Stop, match="had its reviews"):
        auto.run(f"{REPO}#1")


def test_a_repository_that_is_not_listed_is_refused(world):
    with pytest.raises(auto.Stop, match="not on the list"):
        auto.run("example-org/secret-sauce#1")
    assert not starts()


def test_a_second_review_needs_a_serious_finding_and_new_commits(world):
    world.pull()
    world.result = saved([finding()])
    auto.run()
    with pytest.raises(auto.Stop, match="waiting"):
        auto.run()
    for commit in (NEW, "d" * 40):
        world.pulls[0]["headRefOid"] = commit
        if commit == NEW:
            auto.run()
    with pytest.raises(auto.Stop, match="waiting"):
        auto.run()
    assert len(world.comments) == starts() == 2


def test_minor_findings_do_not_earn_a_second_review(world):
    world.pull()
    world.result = saved([finding(severity="minor")])
    auto.run()
    world.pulls[0]["headRefOid"] = NEW
    with pytest.raises(auto.Stop, match="waiting"):
        auto.run()


def test_a_failed_review_is_retried_once_and_says_nothing_private(world):
    world.pull()
    world.error = "review: the session gave no answer: the kettle password is hunter2"
    for _ in range(2):
        with pytest.raises(auto.Stop, match=r"^the review failed: the session gave no answer$"):
            auto.run()
    with pytest.raises(auto.Stop, match="waiting"):
        auto.run()
    assert starts() == 2


def test_three_failures_in_a_row_stop_until_setup(world):
    world.error = "Traceback"
    for number in (1, 2):
        world.pull(number)
    for _ in range(3):
        with pytest.raises(auto.Stop, match="unexpected error"):
            auto.run()
    with pytest.raises(auto.Stop, match="last 3 reviews failed"):
        auto.run()
    auto.setup()
    assert auto.pending()


def test_a_busy_machine_spends_nothing(world, monkeypatch):
    world.pull()
    monkeypatch.setattr(auto.review, "busy", lambda: True)
    with pytest.raises(auto.Stop, match="busy"):
        auto.run()
    assert not starts()


# --- Posting


@pytest.mark.parametrize("repo", [None, {"private": False, "visibility": "public"}])
def test_nothing_is_posted_unless_the_repository_is_private(world, repo, monkeypatch):
    world.pull()
    reviewer = world.reviewer

    def goes_public(command, lock):
        world.repo = repo
        return reviewer(command, lock)

    monkeypatch.setattr(auto, "run_reviewer", goes_public)
    with pytest.raises(auto.Stop, match="not confirmed private"):
        auto.run()
    assert not world.comments
    assert not auto.unposted(auto.read_ledger())


def test_a_listed_public_repository_stops_before_a_review(world):
    world.pull()
    world.repo = {"private": False, "visibility": "public"}
    with pytest.raises(auto.Stop, match="not private"):
        auto.run()
    assert not starts()


def test_a_repository_taken_off_the_list_gets_no_comment(world):
    world.pull()
    auto.run(hold=True)
    (auto.state_folder() / "repositories.txt").write_text("example-org/other\n")
    with pytest.raises(auto.Stop, match="not listed"):
        auto.run()
    assert not world.comments


@pytest.mark.parametrize("change", [{"headRefOid": NEW}, {"state": "closed"}])
def test_a_changed_or_closed_pull_request_gets_no_comment(world, change):
    world.pull()
    auto.run(hold=True)
    world.pulls[0] |= change
    assert "saved, not posted" in auto.run()
    assert not world.comments
    assert list((auto.state_folder() / "results").glob("*.json"))


def test_a_comment_whose_answer_was_lost_is_not_posted_again(world):
    world.pull()
    world.lose_answer = True
    with pytest.raises(auto.Stop, match="GitHub"):
        auto.run()
    assert auto.pending() == "a finished review is waiting to be posted"
    assert auto.run().startswith("already posted")
    assert len(world.comments) == starts() == 1


def test_someone_else_cannot_fake_the_marker(world):
    world.pull()
    fake = {"user": {"login": "guest"}, "html_url": "", "body": auto.marker(OLD)}
    world.comments.append(fake)
    auto.run()
    assert len(world.comments) == 2


def test_two_runs_at_once(world):
    world.pull()
    with auto.locked():
        for command in (auto.run, auto.pending):
            with pytest.raises(auto.Stop, match="another run"):
                command()
    assert not starts()


def test_github_is_called_with_pages_and_errors_stay_quiet(monkeypatch):
    calls = []

    def gh(command, **options):
        calls.append(command)
        if options["input"]:
            raise subprocess.CalledProcessError(1, command, "kettle", "kettle")
        return subprocess.CompletedProcess(command, 0, '{"a": 1}{"a": 2}\n', "")

    monkeypatch.setattr(auto.subprocess, "run", gh)
    assert auto.github("graphql", pages=True) == [{"a": 1}, {"a": 2}]
    assert calls[0] == ("gh", "api", "graphql", "--paginate")
    with pytest.raises(auto.Stop, match=r"^GitHub did not answer as expected$"):
        auto.github("x", body={"body": "kettle"})


def test_a_reviewer_that_takes_too_long_ends_its_session(tmp_path, monkeypatch):
    """The real reviewer, with a pretend claude that never answers."""
    claude = tmp_path / "claude"
    claude.write_text(f"#!/bin/sh\necho $$ > {tmp_path}/pid\nexec sleep 60\n")
    claude.chmod(0o755)
    script = (
        "import signal, review; from pathlib import Path; "
        "signal.signal(signal.SIGTERM, review.stop); "
        f"review.ask('x', {{}}, Path({str(tmp_path)!r}), 'low')"
    )
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")
    monkeypatch.setenv("PYTHONPATH", str(Path(auto.__file__).parent))
    monkeypatch.setattr(auto, "REVIEW_SECONDS", 2)
    command = [sys.executable, "-B", "-c", script]
    with (tmp_path / "lock").open("w") as lock, pytest.raises(subprocess.TimeoutExpired):
        auto.run_reviewer(command, lock)
    pid = int((tmp_path / "pid").read_text())
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)


# --- Untrusted text

HOSTILE = (
    "@octocat fixes #12, closes example-org/teapot#3, resolves AB-7 <img src=x onerror=y>"
    " ![x](http://evil.example/p.png) [y](javascript:z) www.evil.example </details>"
    " `@octocat #4 https://evil.example/q` ``` <!-- claude-review --> $`x`$"
    "\n\n# Heading\n- [ ] task | a | b |"
)


def test_hostile_text_is_only_text():
    bad = finding(title=HOSTILE, failure=HOSTILE, file=f"code/`{HOSTILE}", check=HOSTILE)
    text = auto.comment(saved([bad], [bad]))
    assert not re.search(r"[@#][\w]", text)
    assert "://" not in text
    assert "www." not in text
    assert "AB-7" not in text
    assert "```" not in text
    assert "\n# " not in text
    outside_code = re.sub(r"`[^`\n]*`", "", text)
    assert re.findall(r"<[^>]*>", outside_code) == [
        auto.marker(OLD),
        *("<details>", "<summary>", "</summary>", "</details>"),
    ]
    assert not re.search(r"(?<!\\)\[", outside_code)
    assert text.count("`") % 2 == 0


@pytest.mark.parametrize(
    "secret",
    [
        "ghp_" + "a1" * 18,
        "sk-ant-" + "b2" * 20,
        "AKIA" + "Q" * 16,
        "eyJhbGciOi.eyJzdWIi.c2lnbmF0",
        "0123456789abcdef" * 4,
        "Zx9" * 14,
        "hunter2hunter2",
        "https://discord.com/api/webhooks/1/abc",
        "-----BEGIN PRIVATE KEY-----\nMIIabc",
    ],
)
def test_secrets_are_masked(secret):
    bad = finding(title=f"password={secret}", failure=f"The value: {secret}")
    if "hunter" in secret:
        bad["failure"] = f'"password": "{secret}"'
    text = auto.comment(saved([bad], [bad])).replace("\u200b", "")
    assert secret.split("\n")[-1] not in text
    assert "[masked]" in text.replace("\\", "")


def test_a_long_review_stays_below_the_limit():
    many = [finding(title="é<" * 400, failure="é&" * 4000) for _ in range(60)]
    for result in (saved(many), saved([], many)):
        text = auto.comment(result)
        assert len(text.encode()) <= auto.COMMENT_LIMIT
        assert "did not fit" in text
        assert text.count("<details>") == text.count("</details>")


def test_the_comment_says_what_it_is():
    text = auto.comment(saved())
    assert "automated" in text
    assert "does not approve or block" in text
    assert OLD[:12] in text
    assert "1,234 tokens" in text
    assert "not proof" in text
    text = auto.comment(saved([finding()], [finding(title="Too hot")]))
    assert "`kettle.py:7`" in text
    assert text.index("Serious") < text.index("<details>") < text.index("Too hot")
    assert "Rejected because: Line 7 shows it." in text


def test_the_only_change_on_github_is_a_comment():
    source = Path(auto.__file__).read_text()
    assert re.findall(r'"--method", "(\w+)"', source) == ["POST"]
    assert source.count("--method") == source.count("body={") == 1
    assert not re.search(r"/(?:reviews|merge|labels|requested_reviewers|dispatches)\b", source)
    assert not re.search(r"\bmutation\b|gh pr\b|\bAPPROVE|REQUEST_CHANGES", source)
