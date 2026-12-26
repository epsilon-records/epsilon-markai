#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
"""Review one pull request or commit with fresh, read-only Claude Code sessions."""

import argparse
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
from pathlib import Path

MODEL = "claude-opus-5-6"
TOKEN_LIMIT = 3_000_000
SESSION_SECONDS = 30 * 60
TOOLS = {"Read", "Grep", "Glob"}
TOKEN_TYPES = {
    "input": "inputTokens",
    "cache_write": "cacheCreationInputTokens",
    "cache_read": "cacheReadInputTokens",
    "output": "outputTokens",
}
LOCK_FILES = ("package-lock.json", "pnpm-lock.yaml", "yarn.lock", "uv.lock", "poetry.lock")
# Git sets these for hooks. They would point our own git commands at the caller's repository.
CALLER_REPOSITORY = {
    *("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR"),
    *("GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES"),
}
PROMPT = Path(__file__).with_name("prompt.md")


def schema(name, **fields):
    """Describe {name: [{field: type or list of allowed values}]}."""
    properties = {
        key: {"enum": kind} if isinstance(kind, list) else {"type": kind}
        for key, kind in fields.items()
    }
    item = {"type": "object", "properties": properties, "required": list(fields)}
    items = {"type": "array", "items": item}
    return {"type": "object", "properties": {name: items}, "required": [name]}


SEVERITY = ["serious", "minor"]
FIND_SCHEMA = schema(
    "findings",
    file="string",
    line="integer",
    severity=SEVERITY,
    title="string",
    failure="string",
    evidence="string",
)
CHECK_SCHEMA = schema(
    "verdicts",
    id="integer",
    verdict=["confirmed", "dropped"],
    severity=SEVERITY,
    evidence="string",
)


class ReviewError(Exception):
    pass


def clean_env():
    """Pass no tokens or API keys on, so that Claude Code uses its own sign-in."""
    return {key: os.environ[key] for key in ("HOME", "PATH", "LANG", "TMPDIR") if key in os.environ}


def outside_env():
    return {key: value for key, value in os.environ.items() if key not in CALLER_REPOSITORY}


def output_of(*command, cwd=None):
    done = subprocess.run(  # noqa: S603
        command, cwd=cwd, env=outside_env(), capture_output=True, text=True, check=False
    )
    if done.returncode:
        raise ReviewError(f"{command[0]} failed: {done.stderr.strip()}")
    return done.stdout


def resolve(repo, target, base):
    """Return the full commit and its merge base with the base branch as it was then."""
    if target.isdigit() and len(target) < 7:
        pull = json.loads(output_of("gh", "api", f"repos/{repo}/pulls/{target}"))
        target, base = pull["head"]["sha"], base or pull["base"]["sha"]
    if not base:
        raise ReviewError("a commit needs --base")
    compared = json.loads(output_of("gh", "api", f"repos/{repo}/compare/{base}...{target}"))
    commit = json.loads(output_of("gh", "api", f"repos/{repo}/commits/{target}"))["sha"]
    return commit, compared["merge_base_commit"]["sha"]


def export(url, commit, merge_base, folder):
    """Write change.diff and code/ without history, remotes or links. Return the size."""
    with tempfile.TemporaryDirectory() as temporary:
        store = Path(temporary, "store")
        git = ("git", "-c", "credential.helper=", "-c", "credential.helper=!gh auth git-credential")
        output_of(*git, "init", "--quiet", "--bare", str(store))
        output_of(*git, "fetch", "--quiet", "--depth=1", url, commit, merge_base, cwd=store)
        # The change must not be able to hide files with its own .gitattributes.
        (store / "info").mkdir(exist_ok=True)
        (store / "info/attributes").write_text("* -export-ignore -export-subst\n")
        archive = Path(temporary, "code.tar")
        output_of("git", "archive", f"--output={archive}", commit, cwd=store)
        code = folder / "code"
        code.mkdir()
        with tarfile.open(archive) as tar:
            members = tar.getmembers()
            links = [m.name for m in members if m.issym() or m.islnk()]
            # The data filter refuses paths outside the folder.
            tar.extractall(code, [m for m in members if m.isfile() or m.isdir()], filter="data")
        diff = ("git", "diff", "--no-ext-diff", "--no-textconv", "-M", merge_base, commit)
        without_locks = ("--", ".", *(f":(exclude,glob)**/{name}" for name in LOCK_FILES))
        output_of(*diff, f"--output={folder / 'change.diff'}", *without_locks, cwd=store)
        added = deleted = 0
        rows = output_of(*diff, "--numstat", cwd=store).splitlines()
        for row in rows:
            plus, minus, _ = row.split("\t", 2)
            added, deleted = added + int(plus.strip("-") or 0), deleted + int(minus.strip("-") or 0)
    if not rows:
        raise ReviewError("the diff is empty; check --base")
    return {"lines_added": added, "lines_deleted": deleted, "links_left_out": links}


def claude_command(effort, answer_schema):
    return [
        *("claude", "--print", "--model", MODEL, "--effort", effort),
        # Read-only tools, which --restricted confines to the working directory.
        *("--restricted", "--tools", ",".join(sorted(TOOLS)), "--permission-mode", "dontAsk"),
        # No CLAUDE.md, hooks, plugins or MCP servers, and no saved session.
        *("--safe-mode", "--strict-mcp-config", "--no-chrome", "--no-session-persistence"),
        *("--output-format", "stream-json", "--verbose"),
        *("--json-schema", json.dumps(answer_schema)),
    ]


def check_limits(start):
    """Refuse a session that has more than it should, before it reads anything."""
    extra = set(start["tools"]) - TOOLS - {"StructuredOutput"}
    if extra or start["mcp_servers"] or start["apiKeySource"] != "none":
        raise ReviewError(f"unsafe session: {extra}, {start['mcp_servers']}, API key?")


def spent(message_usage):
    """Add up the tokens so far, from the last usage seen for each message."""
    return sum(
        usage.get(key) or 0
        for usage in message_usage.values()
        for key in (
            "input_tokens",
            "cache_creation_input_tokens",
            "cache_read_input_tokens",
            "output_tokens",
        )
    )


def read_events(lines, token_limit):
    """Follow a session's events. Return its result, or raise if it breaks a limit."""
    usage, result = {}, None
    for line in lines:
        event = json.loads(line)
        if event["type"] == "system" and event.get("subtype") == "init":
            check_limits(event)
        elif event["type"] == "assistant":
            usage[event["message"]["id"]] = event["message"]["usage"]
            if spent(usage) > token_limit:
                raise ReviewError(f"stopped: more than {token_limit} tokens")
        elif event["type"] == "result":
            result = event
    if not result or result["is_error"] or "structured_output" not in result:
        raise ReviewError(f"the session gave no answer: {(result or {}).get('result')}")
    return result


def ask(prompt, answer_schema, folder, effort, token_limit=TOKEN_LIMIT):
    """Run one session in the folder. Return its answer and what it used, per model."""
    started = time.monotonic()
    process = subprocess.Popen(  # noqa: S603
        claude_command(effort, answer_schema),
        cwd=folder,
        env=clean_env(),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    timer = threading.Timer(SESSION_SECONDS, process.kill)
    timer.start()
    try:
        process.stdin.write(prompt)
        process.stdin.close()
        result = read_events(process.stdout, token_limit)
    finally:
        timer.cancel()
        process.kill()
        process.wait()
    # modelUsage includes subagents and helper models.
    models = {
        model: {name: used[key] for name, key in TOKEN_TYPES.items()}
        | {"list_price_usd": used["costUSD"]}
        for model, used in result["modelUsage"].items()
    }
    total = sum(used[name] for used in models.values() for name in TOKEN_TYPES)
    if total > token_limit:
        raise ReviewError(f"stopped: more than {token_limit} tokens")
    return result["structured_output"], {
        "models": models,
        "tokens": total,
        "seconds": round(time.monotonic() - started),
        "denied": [denial["tool_input"] for denial in result.get("permission_denials", [])],
    }


def merge(findings, verdicts):
    """Split the findings into confirmed and dropped. No verdict means dropped."""
    by_id = {verdict["id"]: verdict for verdict in verdicts}
    kept, dropped = [], []
    for number, finding in enumerate(findings, 1):
        verdict = by_id.get(number, {"verdict": "dropped", "evidence": "The check skipped it."})
        checked = finding | {"check": verdict["evidence"]}
        if verdict["verdict"] == "confirmed":
            kept.append(checked | {"severity": verdict["severity"]})
        else:
            dropped.append(checked)
    kept.sort(key=lambda finding: finding["severity"] != "serious")
    return kept, dropped


def prompts():
    shared, find, check = re.split(r"<!-- (?:find|check) -->\n", PROMPT.read_text())
    return shared + find, shared + check


def busy():
    memory = re.search(r"MemAvailable:\s+(\d+)", Path("/proc/meminfo").read_text())
    return os.getloadavg()[0] > 8 or int(memory[1]) < 3 * 1024 * 1024


def review(folder, effort):
    find, check = prompts()
    found, find_usage = ask(find, FIND_SCHEMA, folder, effort)
    findings, sessions = found["findings"], {"find": find_usage}
    verdicts = []
    if findings:
        numbered = [{"id": number} | finding for number, finding in enumerate(findings, 1)]
        left = TOKEN_LIMIT - find_usage["tokens"]
        question = check + json.dumps(numbered, indent=1)
        checked, sessions["check"] = ask(question, CHECK_SCHEMA, folder, effort, left)
        verdicts = checked["verdicts"]
    kept, dropped = merge(findings, verdicts)
    return {"findings": kept, "dropped": dropped, "sessions": sessions}


def stop(*_):
    """Leave through every `finally`, which end the session and remove the copy."""
    raise ReviewError("stopped by a signal")


def main():
    signal.signal(signal.SIGTERM, stop)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", help="owner/name")
    parser.add_argument("target", help="pull request number or commit")
    parser.add_argument("--base", help="base branch or commit; a pull request has its own")
    parser.add_argument("--effort", choices=("low", "medium"), default="medium")
    parser.add_argument("--output", type=Path, required=True, help="JSON file to write")
    args = parser.parse_args()
    if busy():
        raise ReviewError("the machine is busy; try again later")
    commit, merge_base = resolve(args.repo, args.target, args.base)
    folder = Path(tempfile.mkdtemp(prefix="review-"))
    try:
        size = export(f"https://github.com/{args.repo}", commit, merge_base, folder)
        report = {
            "repo": args.repo,
            "commit": commit,
            "merge_base": merge_base,
            "model": MODEL,
            "effort": args.effort,
            "reviewer_sha256": hashlib.sha256(
                Path(__file__).read_bytes() + PROMPT.read_bytes()
            ).hexdigest(),
        }
        report |= size | review(folder, args.effort)
    finally:
        shutil.rmtree(folder)
    descriptor = os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w") as file:
        json.dump(report, file, indent=2)
    print(f"{len(report['findings'])} findings in {args.output}")


if __name__ == "__main__":
    try:
        main()
    except ReviewError as error:
        sys.exit(f"review: {error}")
