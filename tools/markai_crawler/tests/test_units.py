# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
"""Configuration, scanning, includes, the OpenRouter client and the systemd units."""

import http.client
import http.server
import json
import os
import shutil
import subprocess
import sys
import threading
import tomllib
from dataclasses import replace
from pathlib import Path

import pytest

from ma.parser import locate_directives, parse_document
from markai_crawler import cli
from markai_crawler.budget import Budget, LimitReached
from markai_crawler.config import ConfigError, Limits, ScanLimits, parse_config
from markai_crawler.github import GitHub, GitHubError
from markai_crawler.gitrepo import Entry
from markai_crawler.instructions import Instruction, plan, resolve
from markai_crawler.openrouter import OpenRouterRunner, Transport
from markai_crawler.paths import looks_secret, matches, path_problem
from markai_crawler.publish import quote
from markai_crawler.runner import Edit, Proposal, RunnerError, RunnerUnavailable, Task
from markai_crawler.scan import scan_repository
from markai_crawler.secretscan import find_secrets

DEPLOY = Path(__file__).resolve().parents[1] / "deploy"
DEFINE = "@ai:def /update_docs\n@ai:end\n"
CALL = '@ai: /update_docs paths="README.md" purpose="p"\n'


def settings(**changes):
    return {**tomllib.loads((DEPLOY / "markai-crawler.toml").read_text()), **changes}


# Configuration


def test_shipped_configuration_is_a_dry_run_of_both_repositories():
    config = parse_config(settings())
    assert (
        not config.writes
        and not parse_config({k: v for k, v in settings().items() if k != "mode"}).writes
    )
    assert [r.name for r in config.repositories] == [
        "epsilon-records/markai",
        "epsilon-records/epsilon-knowledge",
    ]


def repository(**changes):
    return {**settings()["repositories"][0], **changes}


@pytest.mark.parametrize(
    "changes",
    [
        {"mode": "yes"},
        {"typo": 1},
        {"state_dir": "relative"},
        {"repositories": []},
        {"mode": "write", "agent": {}},
        {"agent": {"provider": "openrouter", "model": "x"}},
        {"agent": {"zdr": 1}},
        {"branch_prefix": "main"},
        {"branch_prefix": "../x"},
        {"limits": {}},
        {"github": {"credential": "../key"}},
        {"repositories": [repository(name="../x")]},
        {"repositories": [repository(allowed_commands=["/sync"])]},
        {"repositories": [repository(doc_globs=["../*.md"])]},
        {"repositories": [repository(limits={"calls": -1})]},
        {"repositories": [repository(limits={"calls": True})]},
        {"repositories": [repository(), repository()]},
    ],
)
def test_unsafe_configuration_is_refused(changes):
    with pytest.raises(ConfigError):
        parse_config(settings(**changes))


def test_own_instruction_runs_and_cannot_edit_itself():
    markai = parse_config(settings()).repositories[0]
    text = (DEPLOY.parents[2] / "MARKAI.md").read_text(encoding="utf-8")
    result = resolve({"MARKAI.md": text}, "c", markai, ScanLimits())
    (instruction,) = result.instructions
    call, reason = plan(instruction, markai)
    assert not result.problems and reason is None and instruction.locked
    assert call.paths == markai.doc_globs
    assert call.allows("README.md", markai) is None
    # Neither the call nor the configuration on its own lets it edit itself.
    assert not matches("MARKAI.md", call.paths) and not matches("MARKAI.md", markai.doc_globs)


# Paths and secrets


def test_globs():
    assert matches("a.md", ["**/*.md"]) and matches("x/y/a.md", ["**/*.md"])
    assert matches("docs/a.md", ["docs/*.md"]) and not matches("docs/x/a.md", ["docs/*.md"])
    assert matches("docs/x/a.md", ["docs/**"]) and not matches("docs", ["docs/**"])
    assert not matches("aXmd", ["a.md"])


@pytest.mark.parametrize(
    "path",
    [
        "",
        "/a",
        "~/a",
        "a//b",
        "a/../b",
        "./a",
        "a/",
        ".git/config",
        "a/.GIT/x",
        "a\\b",
        "C:a",
        "a\nb",
        "a\u202eb",
        "a\u200bb",
        "e\u0301.md",
        "a /b",
        "a./b",
    ],
)
def test_unsafe_paths(path):
    assert path_problem(path)


def test_secret_names_and_contents():
    for path in (
        ".env",
        "x/.env.local",
        "id_rsa",
        "k/server.pem",
        "credentials.json",
        "client_secret.json",
        ".aws/config",
        "a/.npmrc",
        "prod.tfvars",
    ):
        assert looks_secret(path), path
    for path in ("README.md", ".env.example", "docs/secret-scanning.md", "monkey.py", "keys.py"):
        assert not looks_secret(path), path
    for text in (
        "AKIA" + "ABCDEFGHIJKLMNOP",
        "-----BEGIN RSA " + "PRIVATE KEY-----",
        "sk-ant-" + "api03-" + "x" * 30,
        "https://user:" + "passw0rd1@host.test/",
    ):
        assert find_secrets("a\n" + text)[0][1] == 2, text
    assert find_secrets("api_key = 'abcd1234" + "abcd1234'", strict=True)
    assert not find_secrets("Set the token in the config. https://example.com:8080/a", strict=True)


# Scanning


class Tree:
    def __init__(self, *rows):
        self.rows = [(Entry(p, m, k, str(i), len(d)), d) for i, (p, m, k, d) in enumerate(rows)]

    def entries(self, commit):
        return [entry for entry, _ in self.rows]

    def read_blobs(self, shas):
        return [self.rows[int(sha)][1] for sha in shas]

    def tree_of(self, commit):
        return "tree"


def test_scan_reports_everything_it_skips():
    key = ("-----BEGIN " + "PRIVATE KEY-----").encode()
    tree = Tree(
        ("a/deep/file.txt", "100644", "blob", b"text"),
        ("link", "120000", "blob", b"/etc/passwd"),
        ("sub", "160000", "commit", b""),
        ("logo.png", "100644", "blob", b"\x89\0"),
        ("latin.txt", "100644", "blob", b"\xe9"),
        (".env", "100644", "blob", b"A=1"),
        ("notes.md", "100644", "blob", key),
        ("big.txt", "100644", "blob", b"x" * 200),
        ("bad\nname.md", "100644", "blob", b"x"),
    )
    scan = scan_repository(tree, "c", ScanLimits(file_bytes=100))
    assert scan.files == {"a/deep/file.txt": "text"}
    assert {s.path: s.reason for s in scan.skipped} == {
        "link": "symlink",
        "sub": "submodule",
        "logo.png": "binary",
        "latin.txt": "not-utf-8",
        ".env": "secret-name",
        "notes.md": "secret-content",
        "big.txt": "oversized",
        "bad\nname.md": "unsafe-path",
    }


def test_scan_limits():
    tree = Tree(*((f"{n}.txt", "100644", "blob", b"12345") for n in range(4)))
    reasons = [s.reason for s in scan_repository(tree, "c", ScanLimits(files=3)).skipped]
    assert reasons == ["file-limit"]
    reasons = [s.reason for s in scan_repository(tree, "c", ScanLimits(total_bytes=12)).skipped]
    assert reasons == ["total-size-limit"] * 2


# Parsing and includes


def find(files, **limits):
    config = parse_config(settings()).repositories[0]
    result = resolve(files, "c0", config, ScanLimits(**limits))
    return result, {(p["path"], p["line"], p["kind"]) for p in result.problems}


def test_positions_agree_with_the_document_parser():
    lines = ("x\n" + DEFINE + "y\n" + CALL + '@ai:cmd\n{"a": 1}\n@ai:end').split("\n")
    located, remaining = locate_directives(lines)
    assert [(k, i["command"], a, b) for k, i, a, b in located] == [
        ("definition", "/update_docs", 2, 3),
        ("instruction", "/update_docs", 5, 5),
        ("instruction", "cmd", 6, 8),
    ]
    assert parse_document(lines) == ([located[1][1], located[2][1]], remaining)


def test_instruction_sources():
    result, problems = find(
        {
            "a.md": "```\n" + DEFINE + CALL + "```\n" + CALL,
            "b.md": DEFINE + CALL,
            "code.py": DEFINE + CALL,
            "website/w.md": DEFINE + CALL,
            "z.md": DEFINE + '@ai: /update_docs prio="true" paths="README.md" purpose="first"\n',
        }
    )
    assert [i.location for i in result.instructions] == ["z.md:3", "b.md:3"]
    assert problems == {("a.md", 6, "not-an-instruction")}
    assert [o["path"] for o in result.outside] == ["code.py", "website/w.md"]


def test_includes_stay_inside_the_repository():
    result, problems = find(
        {
            "a.md": '@ai:include="x/b.ma"\n@ai:include="../../etc/p.ma"\n@ai:include="/etc/p.ma"\n'
            '@ai:include="none.ma"\n',
            "x/b.ma": '@ai:include="c.ma"\n',
            "x/c.ma": '@ai:include="b.ma"\n' + DEFINE + CALL,
        }
    )
    assert problems == {
        ("a.md", 2, "include-outside-repository"),
        ("a.md", 3, "include-outside-repository"),
        ("a.md", 4, "include-missing-or-skipped"),
        ("x/c.ma", 1, "include-cycle"),
    }
    (found,) = result.instructions
    assert (found.location, found.commit, found.included_from) == ("x/c.ma:4", "c0", "x/b.ma:1")


def test_include_and_instruction_limits():
    chain = {f"{n}.ma": f'@ai:include="{n + 1}.ma"\n' for n in range(5)} | {"5.ma": ""}
    assert ("2.ma", 1, "include-depth") in find(chain, include_depth=2)[1]
    assert not find(chain, include_depth=5)[1]
    assert "include-count" in {kind for *_, kind in find(chain, includes=2)[1]}
    many, problems = find({"a.md": DEFINE + CALL * 5}, instructions=2)
    assert len(many.instructions) == 2 and ("a.md", 5, "instruction-count") in problems


@pytest.mark.parametrize(
    "command, attributes, reason",
    [
        ("/sync", {}, "allowlist"),
        ("cmd", {}, "allowlist"),
        ("/update_docs", {"paths": "a.md"}, "required"),
        ("/update_docs", {"paths": "../a.md", "purpose": "p"}, "unsafe path"),
        ("/update_docs", {"paths": "a.md", "purpose": "p", "sec": "ring0"}, "person"),
        ("/update_docs", {"paths": "a.md", "purpose": "p", "shell": "x"}, "unknown attribute"),
    ],
)
def test_only_valid_allowed_commands_are_planned(command, attributes, reason):
    config = parse_config(settings()).repositories[0]
    call, why = plan(Instruction(command, attributes, "a.md", 1, "c"), config)
    assert call is None and reason in why


# OpenRouter client, against a local HTTP server

LIMITS = Limits(calls=5, tokens=200_000, usd=1.0, passes=2, seconds=1000)
TASK = Task(
    "o/r",
    "Keep it right",
    ("README.md",),
    {"README.md": "old"},
    {"README.md": "old", "app.py": "PORT = 1"},
)
USAGE = {"prompt_tokens": 1500, "completion_tokens": 100, "cost": 0.0002}
EDIT = {"path": "README.md", "old_text": "old", "new_text": "new"}
DONE = ("propose_edits", {"summary": "s", "edits": [EDIT]})


def reply(*calls, reason="tool_calls", usage=USAGE, **message):
    calls = [
        {
            "id": f"c{i}",
            "type": "function",
            "function": {
                "name": name,
                "arguments": args if isinstance(args, str) else json.dumps(args),
            },
        }
        for i, (name, args) in enumerate(calls)
    ]
    return (
        200,
        {},
        {
            "usage": usage,
            "choices": [
                {
                    "finish_reason": reason,
                    "message": {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": calls,
                        **message,
                    },
                }
            ],
        },
    )


def failure(status, headers=None, http_status=None, **metadata):
    return (
        http_status or status,
        headers or {},
        {"error": {"code": status, "message": "quoted private text", "metadata": metadata}},
    )


class Api:
    """A server that answers from a script. None closes the connection."""

    def __init__(self, *script):
        self.script, self.sent, self.headers, self.slept = list(script), [], [], []

    def run(self, limits=LIMITS, **agent):
        api = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                api.sent.append(json.loads(body))
                api.headers.append((self.path, dict(self.headers)))
                step = api.script.pop(0)
                if step is None:
                    return
                status, headers, data = step
                self.send_response(status)
                for item in headers.items():
                    self.send_header(*item)
                self.end_headers()
                self.wfile.write(data if isinstance(data, bytes) else json.dumps(data).encode())

            def log_message(self, *args):
                pass

        self.budget = Budget(limits, "repository")
        config = replace(parse_config(settings()).agent, **agent)
        with http.server.HTTPServer(("127.0.0.1", 0), Handler) as server:
            threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
            transport = Transport(
                "key-value",
                lambda timeout: http.client.HTTPConnection(*server.server_address, timeout=timeout),
            )
            try:
                return OpenRouterRunner(config, transport, self.slept.append).propose(
                    TASK, self.budget
                )
            finally:
                server.shutdown()


def test_request_privacy_and_reported_cost():
    api = Api(reply(DONE))
    assert api.run() == Proposal((Edit("README.md", "old", "new"),), "s")
    (path, headers), body = api.headers[0], api.sent[0]
    assert path == "/api/v1/chat/completions" and headers["Authorization"] == "Bearer key-value"
    assert body["model"] == "deepseek/deepseek-v4.1-flash-1214"
    assert body["provider"] == {
        "data_collection": "deny",
        "zdr": True,
        "require_parameters": True,
        "max_price": {"prompt": "0.15", "completion": "0.6"},
    }
    assert body["plugins"] == [{"id": "web", "enabled": False}]
    assert [t["function"]["name"] for t in body["tools"]] == ["read_files", "propose_edits"]
    assert json.loads(body["messages"][1]["content"])["task"]["purpose"] == "Keep it right"
    assert api.budget.usage()["tokens"] == 1600 and api.budget.usd == pytest.approx(0.0002)
    assert "key-value" not in repr(Transport("key-value"))


@pytest.mark.parametrize(
    "usage",
    [
        {"prompt_tokens": 1500, "completion_tokens": 100},
        {**USAGE, "cost": 0, "is_byok": True},
        {**USAGE, "cost": -1},
    ],
)
def test_cost_falls_back_to_the_configured_prices(usage):
    api = Api(reply(DONE, usage=usage))
    api.run()
    assert api.budget.usd == pytest.approx((1500 * 0.15 + 100 * 0.6) / 1e6)


def test_data_collection_stays_denied_without_zero_retention():
    api = Api(reply(DONE))
    api.run(zdr=False)
    assert api.sent[0]["provider"]["zdr"] is False
    assert api.sent[0]["provider"]["data_collection"] == "deny"


def test_model_can_only_read_scanned_files():
    details = [{"type": "reasoning.text", "text": "t"}]
    api = Api(
        reply(
            ("read_files", {"paths": ["app.py", "/etc/passwd"]}),
            reasoning="t",
            reasoning_details=details,
        ),
        reply(DONE),
    )
    api.run()
    _, _, assistant, result = api.sent[1]["messages"]
    assert assistant["reasoning_details"] == details and "reasoning" not in assistant
    assert result["role"] == "tool" and result["tool_call_id"] == "c0"
    assert json.loads(result["content"]) == {
        "untrusted_files": {"app.py": "PORT = 1", "/etc/passwd": None}
    }


@pytest.mark.parametrize(
    "bad",
    [
        reply(),
        reply(reason="stop", content="Here are the edits"),
        reply(("propose_edits", "{")),
        reply(("propose_edits", {"edits": []})),
        reply(("propose_edits", {"summary": 1, "edits": []})),
        reply(("propose_edits", {"summary": "s", "edits": [{**EDIT, "mode": "x"}]})),
        reply(("propose_edits", {"summary": "s", "edits": [{"path": "README.md"}]})),
        reply(("bash", {"paths": ["x"]})),
        reply(DONE, DONE),
        reply(("read_files", {"paths": "x"})),
        reply(("read_files", [])),
        (200, {}, {"usage": USAGE, "choices": []}),
    ],
)
def test_malformed_output_is_retried_a_few_times(bad):
    api = Api(bad, bad, reply(DONE))
    assert api.run().summary == "s"
    assert api.sent[0] == api.sent[2] and api.budget.calls == 3
    api = Api(*[bad] * 5)
    with pytest.raises(RunnerError, match="3 times in a row"):
        api.run()
    assert len(api.sent) == 3 and api.budget.tokens == 3 * 1600


@pytest.mark.parametrize(
    "answer, error, text",
    [
        (reply(DONE, reason="length"), RunnerError, "max_output_tokens"),
        (reply(reason="content_filter"), RunnerError, "refused"),
        (reply(DONE, usage=None), RunnerError, "usage is missing"),
        ((200, {}, b"<html>"), RunnerError, "usage is missing"),
        (failure(400), RunnerError, "refused"),
        (failure(401), RunnerUnavailable, "API key"),
        (failure(402, limit_source="openrouter_key_limit"), RunnerUnavailable, "spending limit"),
        (failure(403, limit_source="openrouter_key_limit"), RunnerUnavailable, "spending limit"),
        (failure(403, error_type="content_policy_violation"), RunnerError, "guardrail"),
        (failure(404), RunnerUnavailable, "zero data retention.*not relaxed"),
        (failure(429, {"X-Should-Retry": "false"}), RunnerUnavailable, "rate limit"),
        (failure(429, {"Retry-After": "3600"}), RunnerUnavailable, "rate limit"),
    ],
)
def test_final_failures_are_explained_and_not_retried(answer, error, text):
    api = Api(answer, reply(DONE))
    with pytest.raises(error, match=text) as caught:
        api.run()
    assert len(api.sent) == 1 and not api.slept
    assert "private" not in str(caught.value)


@pytest.mark.parametrize(
    "answer, delays",
    [
        (failure(429, {"Retry-After": "7"}), [7, 7]),
        (failure(429, {"Retry-After": "nan"}), [1, 2]),
        (failure(402, {"Retry-After": "5"}, limit_source="openrouter_in_flight_budget"), [5, 5]),
        (failure(503), [1, 2]),
        (failure(502, http_status=200), [1, 2]),
        (None, [1, 2]),
    ],
)
def test_passing_failures_are_retried_with_the_same_requirements(answer, delays):
    api = Api(answer, reply(DONE))
    assert api.run().edits
    api = Api(*[answer] * 5)
    with pytest.raises(RunnerUnavailable):
        api.run()
    assert api.slept == delays and len(api.sent) == 3
    assert all(body["provider"] == api.sent[0]["provider"] for body in api.sent)


def test_uncertain_requests_stay_charged_and_refused_ones_do_not():
    api = Api(None, None, None)
    with pytest.raises(RunnerUnavailable, match="RemoteDisconnected"):
        api.run()
    assert api.budget.tokens > 3 * 32_000 and api.budget.usd > 0
    api = Api(failure(404))
    with pytest.raises(RunnerUnavailable):
        api.run()
    assert api.budget.usage()["tokens"] == 0 and api.budget.usd == pytest.approx(0)


@pytest.mark.parametrize("name, value", [("tokens", 6000), ("usd", 0.01)])
def test_a_request_that_could_exceed_a_limit_is_not_sent(name, value):
    api = Api(reply(DONE))
    with pytest.raises(LimitReached, match=name):
        api.run(Limits(**{**vars(LIMITS), name: value}))
    assert not api.sent


# GitHub, command line and deployment


def test_gh_wrapper(tmp_path):
    fake = tmp_path / "gh"
    fake.write_text(
        '#!/bin/sh\n[ "$1" = api ] && { echo "bad" >&2; exit 1; }\n'
        'echo "[{\\"number\\":2,\\"headRefName\\":\\"p/x\\",\\"headRefOid\\":\\"s\\",'
        '\\"isCrossRepository\\":false,\\"url\\":\\"u\\"},{\\"number\\":1,\\"headRefName\\":'
        '\\"p/y\\",\\"headRefOid\\":\\"s\\",\\"isCrossRepository\\":true,\\"url\\":\\"u\\"}]"\n'
    )
    fake.chmod(0o755)
    github = GitHub({"PATH": f"{tmp_path}:{os.environ['PATH']}"})
    # Forks can use any branch name, so their pull requests do not count.
    assert [p.number for p in github.open_pull_requests("o/r", "main", "p")] == [2]
    with pytest.raises(GitHubError, match="bad"):
        github.default_branch("o/r")


def test_quoted_text_is_inert_on_github():
    assert quote("```\n@someone <img>") == "```text\n'''\n@someone <img>\n```"


def test_credentials_stay_out_of_the_child_environment(tmp_path, monkeypatch):
    config = parse_config(settings(mode="write"))
    monkeypatch.delenv("CREDENTIALS_DIRECTORY", raising=False)
    with pytest.raises(ConfigError):
        cli.build(config, set())
    monkeypatch.setenv("CREDENTIALS_DIRECTORY", str(tmp_path))
    monkeypatch.setenv("OPENROUTER_API_KEY", "ambient")
    (tmp_path / config.github.credential).write_text("gh-value\n")
    (tmp_path / config.agent.credential).write_text("ai-value\n")
    hidden = set()
    env = cli.build(config, hidden).git_env
    assert hidden == {"gh-value", "ai-value"}
    assert env["GH_TOKEN"] == "gh-value"  # noqa: S105 - a made-up value.
    assert "ai-value" not in env.values() and "ambient" not in env.values()


def test_command_line_reports_configuration_errors(tmp_path, capsys):
    path = tmp_path / "c.toml"
    path.write_text("mode = 1")
    assert cli.main(["run", "--config", str(path)]) == 2
    assert json.loads(capsys.readouterr().err)["event"] == "configuration error"
    assert cli.main(["check-config", "--config", str(DEPLOY / "markai-crawler.toml")]) == 0


@pytest.mark.skipif(not shutil.which("systemd-analyze"), reason="needs systemd-analyze")
def test_systemd_units_verify(tmp_path):
    service = (DEPLOY / "markai-crawler.service").read_text()
    # Verification checks that the program exists, so point it at one that does.
    program = "/opt/markai-crawler/current/bin/markai-crawler"
    assert program in service
    (tmp_path / "markai-crawler.service").write_text(service.replace(program, sys.executable))
    shutil.copy(DEPLOY / "markai-crawler.timer", tmp_path)
    result = subprocess.run(  # noqa: S603 - the test chooses every argument.
        ["systemd-analyze", "verify", "--man=no", *map(str, sorted(tmp_path.iterdir()))],  # noqa: S607 - PATH finds it.
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0 and "markai-crawler" not in result.stderr, result.stderr
    assert "Persistent=true" in (DEPLOY / "markai-crawler.timer").read_text()
