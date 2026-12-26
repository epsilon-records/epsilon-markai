#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
"""Review waiting pull requests in private repositories, one per run, and comment on them."""

import argparse
import fcntl
import json
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

import review

WEEKLY_LIMIT = 50
WEEK = 7 * 24 * 3600
STARTS_PER_PULL = 2
FAILURES_BEFORE_STOP = 3
POST_ATTEMPTS = 2
REVIEW_SECONDS = 75 * 60
COMMENT_LIMIT = 60_000  # GitHub allows 65,536.

PULLS = """query($owner: String!, $name: String!, $endCursor: String) {
  repository(owner: $owner, name: $name) {
    isPrivate
    pullRequests(states: OPEN, first: 100, after: $endCursor) {
      pageInfo { hasNextPage endCursor }
      nodes {
        number isDraft createdAt headRefOid baseRefOid author { __typename }
        timelineItems(itemTypes: READY_FOR_REVIEW_EVENT, last: 1) {
          nodes { ... on ReadyForReviewEvent { createdAt } }
        }
      }
    }
  }
}"""

# Each event in the ledger, with the fields it must have.
EVENTS = {
    "setup": {"at"},
    "start": {"at", "id", "repo", "number", "commit"},
    "reviewed": {"at", "id", "serious", "tokens"},
    "posting": {"at", "id"},
    "closed": {"at", "id", "outcome"},
}


class Stop(Exception):
    """Nothing can be reviewed or posted now. The message is safe to print."""


# --- Private files


def state_folder():
    """A wrong setting must stop everything, not start a new, empty ledger elsewhere."""
    chosen = os.environ.get("ADVERSARIAL_REVIEW_STATE")
    if chosen is None:
        return Path.home() / ".local/state/adversarial-review"
    if not Path(chosen).is_absolute():
        raise Stop("ADVERSARIAL_REVIEW_STATE must be an absolute path")
    return Path(chosen)


def repositories():
    path = state_folder() / "repositories.txt"
    try:
        if path.stat().st_mode & 0o077:
            raise Stop("the repository list can be read by others; set its mode to 600")
        names = path.read_text().split()
    except (OSError, UnicodeError) as error:
        raise Stop("the repository list is missing or cannot be read") from error
    if not names or not all(re.fullmatch(r"[\w.-]+/[\w.-]+", name) for name in names):
        raise Stop("the repository list is damaged")
    return names


def read_ledger():
    path = state_folder() / "ledger.jsonl"
    try:
        if path.stat().st_mode & 0o077:
            raise Stop("the ledger can be read by others; set its mode to 600")
        text = path.read_text()
        entries = [json.loads(line) for line in text.splitlines()]
        complete = text.endswith("\n") and entries[0]["event"] == "setup"
        started = set()
        for entry in entries:
            complete &= entry.keys() >= EVENTS[entry["event"]]
            complete &= isinstance(entry["at"], (int, float))
            if entry["event"] == "start":
                started.add(entry["id"])
            elif entry["event"] != "setup":
                complete &= entry["id"] in started
    except (OSError, ValueError, LookupError, TypeError, AttributeError) as error:
        raise Stop("the ledger is missing or damaged; no review can start") from error
    if not complete:
        raise Stop("the ledger is damaged; no review can start")
    return entries


def record(event, **fields):
    """Add one line to the ledger and make sure that it is on the disk."""
    line = json.dumps({"event": event, "at": time.time()} | fields) + "\n"
    flags = os.O_WRONLY | os.O_APPEND | (os.O_CREAT if event == "setup" else 0)
    descriptor = os.open(state_folder() / "ledger.jsonl", flags, 0o600)
    try:
        os.write(descriptor, line.encode())
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


@contextmanager
def locked():
    with (state_folder() / "lock").open("a") as file:
        try:
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise Stop("another run is in progress") from error
        yield file


def of(entries, event):
    return [entry for entry in entries if entry["event"] == event]


def used(entries):
    """Reviews started in the last 7 days, whatever became of them."""
    return [entry for entry in of(entries, "start") if entry["at"] > time.time() - WEEK]


def unposted(entries):
    """Finished reviews whose comment is not settled, for example after a crash."""
    closed = {entry["id"] for entry in of(entries, "closed")}
    done = {entry["id"] for entry in of(entries, "reviewed")} - closed
    return [entry for entry in of(entries, "start") if entry["id"] in done]


# --- GitHub


def documents(text):
    """Split the pages that gh prints one after the other."""
    found, text = [], text.strip()
    while text:
        page, end = json.JSONDecoder().raw_decode(text)
        found.append(page)
        text = text[end:].lstrip()
    return found


def github(*arguments, body=None, pages=False):
    """Call the GitHub API. An error never carries the answer or the body."""
    extra = (*(("--input", "-") if body else ()), *(("--paginate",) if pages else ()))
    command = ("gh", "api", *arguments, *extra)
    try:
        done = subprocess.run(  # noqa: S603
            command,
            input=json.dumps(body) if body else None,
            capture_output=True,
            text=True,
            timeout=20,
            check=True,
        )
        return documents(done.stdout) if pages else json.loads(done.stdout)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        raise Stop("GitHub did not answer as expected") from error


def open_pulls(repo):
    owner, name = repo.split("/")
    fields = ("-f", f"owner={owner}", "-f", f"name={name}", "-f", f"query={PULLS}")
    pulls = []
    for page in github("graphql", *fields, pages=True):
        found = page["data"]["repository"]
        if found["isPrivate"] is not True:
            raise Stop("a repository on the list is not private")
        for pull in found["pullRequests"]["nodes"]:
            events = pull["timelineItems"]["nodes"]
            ready = events[0]["createdAt"] if events else pull["createdAt"]
            pulls.append(
                {
                    "repo": repo,
                    "number": pull["number"],
                    "commit": pull["headRefOid"],
                    "base": pull["baseRefOid"],
                    "ready": datetime.fromisoformat(ready).timestamp(),
                    "draft": pull["isDraft"],
                    "bot": not pull["author"] or pull["author"]["__typename"] == "Bot",
                }
            )
    return pulls


def is_private(repo):
    try:
        found = github(f"repos/{repo}")
        return found["private"] is True and found["visibility"] == "private"
    except (Stop, LookupError, TypeError):
        return False


# --- What to review


def allowed(pull, entries):
    """Two starts at most: a retry after a failure, or a second look after serious findings."""
    if pull["draft"] or pull["bot"]:
        return False
    starts = [
        entry
        for entry in of(entries, "start")
        if (entry["repo"], entry["number"]) == (pull["repo"], pull["number"])
    ]
    if not starts:
        return True
    if len(starts) >= STARTS_PER_PULL:
        return False
    first = [entry for entry in of(entries, "reviewed") if entry["id"] == starts[0]["id"]]
    return not first or (first[0]["serious"] > 0 and starts[0]["commit"] != pull["commit"])


def waiting(entries):
    """Pull requests to review, the one that has been ready longest first."""
    switched_on = of(entries, "setup")[-1]["at"]
    with ThreadPoolExecutor() as pool:
        pulls = [pull for found in pool.map(open_pulls, repositories()) for pull in found]
    chosen = [pull for pull in pulls if pull["ready"] > switched_on and allowed(pull, entries)]
    return sorted(chosen, key=lambda pull: pull["ready"])


def check_can_start(entries):
    if len(used(entries)) >= WEEKLY_LIMIT:
        raise Stop(f"the limit of {WEEKLY_LIMIT} reviews in 7 days is reached")
    last_setup = max(place for place, entry in enumerate(entries) if entry["event"] == "setup")
    reviewed = {entry["id"] for entry in of(entries, "reviewed")}
    recent = of(entries[last_setup:], "start")[-FAILURES_BEFORE_STOP:]
    if len(recent) == FAILURES_BEFORE_STOP and not reviewed & {entry["id"] for entry in recent}:
        raise Stop(f"the last {FAILURES_BEFORE_STOP} reviews failed; find out why, then run setup")
    if review.busy():
        raise Stop("the machine is busy")


def choose(entries, target=None):
    """Return the next pull request, or the named one, which may be older than the switch-on."""
    check_can_start(entries)
    if not target:
        pulls = waiting(entries)
        if not pulls:
            raise Stop("no pull request is waiting")
        return pulls[0]
    repo, _, number = target.partition("#")
    if repo not in repositories():
        raise Stop("that repository is not on the list")
    for pull in open_pulls(repo):
        if str(pull["number"]) == number and allowed(pull, entries):
            return pull
    raise Stop("that pull request is not open and ready, or has had its reviews")


# --- The comment

SECRETS = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY.*"
    r"|\b(?:gh[a-z]_|github_pat_|glpat-|sk[-_]|pk_|rk_|whsec_|xox[a-z]-|AKIA|ASIA|AIza|eyJ)"
    r"[\w.~+/=-]{8,}"
    r"|https?://[^\s/]*(?:discord|slack)[^\s/]*/[^\s`]*"
    r"|(?<=://)[^\s/@]+:[^\s/@]+(?=@)"
    r"|(?i:(?<=bearer )|(?<=basic ))[\w.~+/=-]{8,}"
    r"|(?i:(?:password|passwd|secret|token|api_?key)[\"']?\s*[:=]\s*[\"']?)(?!-----)[^\s\"'`,;)]{8,}"
    r"|\b[0-9a-fA-F]{32,}\b"
    r"|(?=[\w+=-]*\d)(?=[\w+=-]*[a-z])(?=[\w+=-]*[A-Z])[\w+=-]{32,}"
)


def tame(text, limit):
    """Make untrusted text one plain line: no secrets, mentions, references or web links."""
    text = " ".join(str(text)[:5_000].split())
    text = "".join(letter for letter in text if letter.isprintable())
    text = SECRETS.sub("[masked]", text)
    if len(text) > limit:
        text = text[:limit] + "…"
    # An invisible space ends a mention, a reference such as #1 or AB-1, and a link.
    return re.sub(r"[@#$]|:(?=//)|(?i:www)(?=\.)|(?<=[A-Za-z])-(?=\d)", "\\g<0>\u200b", text)


def prose(text, limit=1500):
    """Keep `code` as code and show everything else exactly as written."""
    parts = re.split(r"`([^`]+)`", tame(text, limit))
    for place, part in enumerate(parts):
        if place % 2:
            parts[place] = f"`{part}`"
        else:
            plain = part.replace("`", "'").replace("&", "&amp;")
            plain = plain.replace("<", "&lt;").replace(">", "&gt;")
            parts[place] = re.sub(r"[\\*_\[\]()!|~#$]", r"\\\g<0>", plain)
    return "".join(parts)


def bullet(finding, dropped=False):
    place = f"{finding['file']}:{finding['line']}".removeprefix("code/")
    place = tame(place, 300).replace("`", "'")
    text = f"- **{prose(finding['title'], 300)}** (`{place}`)  \n  {prose(finding['failure'])}"
    if dropped:
        text += f"  \n  Rejected because: {prose(finding['check'])}"
    return text + "\n"


def marker(commit):
    return f"<!-- claude-review {commit} -->"


def tokens(result):
    return sum(session["tokens"] for session in result["sessions"].values())


def comment(result):
    text = (
        f"{marker(result['commit'])}\n### Automated Claude review\n\n"
        "This is an automated comment. It does not approve or block this pull request.\n\n"
        f"Commit `{result['commit'][:12]}`, {tokens(result):,} tokens.\n"
    )
    if not result["findings"]:
        text += "\nNo problems found. This is not proof that the change is safe.\n"
    end = "\nSome findings did not fit here. The full result is saved locally.\n"
    groups = [
        (f"\n#### {name}\n\n", [f for f in result["findings"] if f["severity"] == severity], "")
        for name, severity in (("Serious", "serious"), ("Minor", "minor"))
    ]
    summary = "\n<details>\n<summary>Rejected by the second check</summary>\n\n"
    groups.append((summary, result["dropped"], "\n</details>\n"))
    for heading, findings, close in groups:
        if not findings:
            continue
        text += heading
        for finding in findings:
            line = bullet(finding, dropped=bool(close))
            if len((text + line + close + end).encode()) > COMMENT_LIMIT:
                return text + close + end
            text += line
        text += close
    return text


# --- Running


def result_path(start):
    return state_folder() / "results" / f"{start['id']}.json"


def run_reviewer(command, lock):
    """Return the exit status and errors. The reviewer never outlives a timeout or interrupt."""
    # The reviewer keeps the lock if this process is killed.
    process = subprocess.Popen(  # noqa: S603
        command,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
        pass_fds=(lock.fileno(),),
    )
    try:
        _, errors = process.communicate(timeout=REVIEW_SECONDS)
    except BaseException:
        process.terminate()  # It ends its own Claude session first.
        process.wait()
        raise
    return process.returncode, errors


def review_pull(pull, lock):
    """Spend one review on the pull request and save the result."""
    start = {key: pull[key] for key in ("repo", "number", "commit")}
    start["id"] = f"{time.time_ns()}-{pull['number']}"
    record("start", **start)
    command = [sys.executable, "-B", str(Path(review.__file__)), pull["repo"], pull["commit"]]
    command += ["--base", pull["base"], "--output", str(result_path(start))]
    try:
        status, errors = run_reviewer(command, lock)
        if status:
            # Only the reviewer's own words. What follows could quote the pull request.
            reason = re.findall(r"^review: ([a-zA-Z ]+)", errors, re.MULTILINE)
            raise Stop(f"the review failed: {reason[0] if reason else 'unexpected error'}")
        result = json.loads(result_path(start).read_text())
        serious = sum(finding["severity"] == "serious" for finding in result["findings"])
        record("reviewed", id=start["id"], serious=serious, tokens=tokens(result))
    except (OSError, ValueError, LookupError, subprocess.SubprocessError) as error:
        raise Stop("the review failed: no usable result") from error
    return start


def already_posted(start):
    me = github("user")["login"]
    path = f"repos/{start['repo']}/issues/{start['number']}/comments?per_page=100"
    for page in github(path, pages=True):
        for found in page:
            if found["user"]["login"] == me and marker(start["commit"]) in found["body"]:
                return found["html_url"]
    return None


def post(start):
    """Post the saved result once, or settle why it cannot be posted."""

    def close(outcome, **more):
        record("closed", id=start["id"], outcome=outcome, **more)

    try:
        text = comment(json.loads(result_path(start).read_text()))
    except (OSError, ValueError, LookupError, TypeError) as error:
        close("not posted: the saved result cannot be read")
        raise Stop("the saved result cannot be read; nothing was posted") from error
    if start["repo"] not in repositories() or not is_private(start["repo"]):
        close("not posted: repository not listed or not confirmed private")
        raise Stop("the repository is not listed or not confirmed private; nothing was posted")
    if url := already_posted(start):
        close("posted", url=url)
        return f"already posted: {url}"
    pull = github(f"repos/{start['repo']}/pulls/{start['number']}")
    if pull["state"] != "open" or pull["head"]["sha"] != start["commit"]:
        close("not posted: the pull request changed or closed")
        return "the pull request changed or closed; the result is saved, not posted"
    attempts = [entry for entry in of(read_ledger(), "posting") if entry["id"] == start["id"]]
    if len(attempts) >= POST_ATTEMPTS:
        close("not posted: GitHub refused the comment")
        raise Stop("GitHub refused the comment twice; the result is saved")
    record("posting", id=start["id"])
    path = f"repos/{start['repo']}/issues/{start['number']}/comments"
    url = github(path, "--method", "POST", body={"body": text})["html_url"]
    close("posted", url=url)
    return f"posted: {url}"


def setup():
    """Save the switch-on time. The ledger keeps every earlier line."""
    repositories()
    results = state_folder() / "results"
    with locked():
        if results.exists():
            read_ledger()
        else:
            results.mkdir()
        record("setup")
    return "ready: only pull requests that become ready from now on count as waiting"


def pending():
    with locked():
        pass
    entries = read_ledger()
    repositories()
    if unposted(entries):
        return "a finished review is waiting to be posted"
    pull = choose(entries)
    return f"ready to review {pull['repo']}#{pull['number']}"


def run(target=None, hold=False):
    with locked() as lock:
        entries = read_ledger()
        if saved := unposted(entries):
            if hold:
                raise Stop("a finished review is waiting to be posted; use run without --hold")
            return post(saved[0])
        start = review_pull(choose(entries, target), lock)
        if hold:
            preview = result_path(start).with_suffix(".md")
            preview.write_text(comment(json.loads(result_path(start).read_text())))
            return f"not posted yet; read {preview}, then use run to post it"
        return post(start)


def status():
    entries = read_ledger()
    recent = used(entries)
    ids = {entry["id"] for entry in recent}
    reviewed = {entry["id"]: entry for entry in of(entries, "reviewed") if entry["id"] in ids}
    closed = {entry["id"]: entry for entry in of(entries, "closed")}
    total = sum(entry["tokens"] for entry in reviewed.values())
    lines = [f"Last 7 days: {len(recent)} of {WEEKLY_LIMIT} reviews, {total:,} tokens"]
    for entry in recent:
        end = closed.get(entry["id"], {})
        state = end.get("outcome") or ("not posted yet" if entry["id"] in reviewed else "no result")
        line = f"  {entry['repo']}#{entry['number']} {entry['commit'][:12]}: {state}"
        lines.append(f"{line} {end.get('url', '')}".rstrip())
    try:
        lines.append(f"Now: {pending()}")
    except Stop as reason:
        lines.append(f"Now: {reason}")
    pulls = waiting(entries)
    lines.append(f"Waiting: {len(pulls)}")
    lines += [f"  {pull['repo']}#{pull['number']}" for pull in pulls]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("setup", help="save the switch-on time")
    commands.add_parser("pending", help="exit 0 only if a review can start now")
    commands.add_parser("status", help="reviews used, tokens and what is waiting")
    one = commands.add_parser("run", help="review one pull request and comment on it")
    one.add_argument("--pull", metavar="OWNER/NAME#NUMBER", help="this one, even if it is older")
    one.add_argument("--hold", action="store_true", help="stop before posting; the next run posts")
    args = parser.parse_args()
    os.umask(0o077)
    if args.command == "run":
        print(run(args.pull, args.hold))
    else:
        print({"setup": setup, "pending": pending, "status": status}[args.command]())


if __name__ == "__main__":
    try:
        main()
    except Stop as reason:
        sys.exit(f"auto_review: {reason}")
    except Exception as error:
        # A traceback could quote private code.
        sys.exit(f"auto_review: unexpected {type(error).__name__}")
