# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
import sys
from pathlib import Path

import pytest
from markdown import Markdown
from typer.testing import CliRunner

from ma import core
from ma.markai_cli.main import MarkAIExtension, MarkAIPreprocessor, app

ROOT = Path(__file__).resolve().parents[3]
SYNC = '@ai:def /sync auto="true"\n@ai:end\n'


def parse_both(path):
    instructions = core.parse_markai_file(path)
    source = path.read_bytes().decode("utf-8")
    remaining = MarkAIPreprocessor(Markdown()).run(source.splitlines())
    md = Markdown(extensions=[MarkAIExtension()])
    md.convert(source)
    converted = []
    for node in md.markai_instructions:
        item = {
            "command": node.command,
            "attributes": {a.key: a.value for a in node.attributes},
        }
        if node.data is not None:
            item["data"] = node.data
        converted.append(item)
    assert converted == instructions
    return instructions, remaining


@pytest.fixture
def document(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    return tmp_path / "input.ma"


def run_cli(path):
    result = CliRunner().invoke(app, ["process", str(path)])
    assert result.exit_code == 0, result.exception


@pytest.mark.parametrize("filename", ["MARKAI_V1.0.md", ".markairules.ma"])
def test_repository_documents_are_inert(filename, document, monkeypatch):
    path = ROOT / filename
    instructions, remaining = parse_both(path)
    assert instructions == []
    if filename.endswith(".md"):
        assert remaining == path.read_text().splitlines()
    else:
        assert not any(line.startswith("@ai:") for line in remaining)
    calls = []
    monkeypatch.setattr(core.plugin_manager, "execute_on_instruction", calls.append)
    run_cli(path)
    assert calls == []
    assert not Path(".markai").exists()


@pytest.mark.parametrize("start, end", [("def", "@ai:end"), ("define", "@endai")])
def test_definition_scope_and_attributes(document, start, end):
    document.write_text(
        "Before\n@ai: /sync\n"
        f'@ai:{start} /sync lock="true"\n'
        '@ai: /sync\nbody="inert"\n'
        f"{end}\nBetween\n"
        '@ai: /sync label = "two words" locked="false" empty=""\nAfter\n'
    )
    instructions, remaining = parse_both(document)
    assert remaining == ["Before", "@ai: /sync", "Between", "After"]
    assert instructions == [
        {"command": "/sync", "attributes": {"lock": "true", "label": "two words", "empty": ""}}
    ]
    assert not Path(".markai").exists()
    run_cli(document)
    assert Path(".markai/LAST_SYNC.txt").read_text().startswith("Last sync: ")


def test_include_and_structured_blocks(document):
    document.write_text(
        '@ai:include=".markairules.ma"\n'
        '@ai:setup\n{"version": "1.0"}\n@ai:end\n'
        'Text\n@ai:cmd\n{\n"nested": [1, true]\n}\n@endai\n'
    )
    instructions, remaining = parse_both(document)
    assert remaining == ["Text"]
    assert instructions == [
        {"command": "include", "attributes": {"include": ".markairules.ma"}},
        {"command": "setup", "attributes": {}, "data": {"version": "1.0"}},
        {"command": "cmd", "attributes": {}, "data": {"nested": [1, True]}},
    ]


@pytest.mark.parametrize(
    "body",
    [
        "  ````ma\n@ai: /sync\n```\n@ai: /sync\n````",
        "~~~text\n@ai: /sync\n~~~~",
        "```\n@ai: /sync",
        "<!--ai-ignore\n@ai: /sync\nai-ignore-->",
        "<!--ai-ignore first ai-ignore--> <!--ai-ignore\n@ai: /sync\nai-ignore-->",
        "<!--ai-ignore\nai-ignore--> <!--ai-ignore\n@ai: /sync\nai-ignore-->",
        "@ai: /sync extra",
        '@ai: /sync auto="unterminated',
        '@ai: /sync a="1" a="2"',
        "@ai: sync",
        "@ai:\n@ai:end\n@endai",
        '@ai:include="file.md"',
        "@ai:def invalid\n@ai: /sync\n@ai:end",
        "@ai:def /other\n@ai: /sync",
        "@ai:cmd\n@ai: /sync\n@ai:end",
        "@ai:setup\n{broken}\n@ai:end",
        "@ai:cmd\n{}",
    ],
)
def test_inert_or_malformed_input(document, body):
    document.write_text(SYNC + body)
    assert parse_both(document) == ([], body.splitlines())
    run_cli(document)
    assert not Path(".markai").exists()


def test_markdown_preserves_examples_and_prose():
    md = Markdown(extensions=[MarkAIExtension(), "fenced_code"])
    html = md.convert(SYNC + "Before\n\n```\n@ai: /sync\n```\n\n@ai: /sync\nAfter")
    assert html.count("@ai: /sync") == 1
    assert "Before" in html and "After" in html
    assert [node.command for node in md.markai_instructions] == ["/sync"]


@pytest.mark.parametrize("priority", ["prio", "preempt"])
def test_duplicate_definition_and_execution_order(document, monkeypatch, caplog, priority):
    document.write_text(
        SYNC + '@ai:def /sync auto="false"\n@ai: /sync\n@ai:end\n'
        f'@ai:def /first {priority}="true"\n@ai:end\n'
        "@ai: /sync\n@ai: /first\n"
    )
    instructions, _ = parse_both(document)
    assert "Line 3: duplicate definition" in caplog.text
    assert instructions[0]["attributes"] == {"auto": "true"}
    calls = []
    monkeypatch.setattr(core, "execute_instruction", calls.append)
    run_cli(document)
    assert calls == instructions[::-1]


def test_cli_version():
    result = CliRunner().invoke(app, ["version"])
    assert result.exit_code == 0
    assert "MarkAI Reference Implementation v1.0" in result.output


@pytest.mark.parametrize(
    "payload",
    [
        "not JSON",
        '{"deep":' * 10_000 + "0" + "}" * 10_000,
        pytest.param(
            '{"large":' + "9" * (sys.get_int_max_str_digits() + 1) + "}",
            marks=pytest.mark.skipif(
                not sys.get_int_max_str_digits(), reason="integer limit disabled"
            ),
        ),
    ],
    ids=["invalid", "too-deep", "oversized-integer"],
)
def test_recovery_after_invalid_block(document, caplog, payload, monkeypatch):
    bad = f"@ai:cmd\n{payload}\n@ai:end"
    document.write_text(SYNC + bad + "\n@ai: /sync")
    instructions, remaining = parse_both(document)
    assert remaining == bad.splitlines()
    assert "Line 3: invalid JSON" in caplog.text
    assert instructions == [{"command": "/sync", "attributes": {"auto": "true"}}]
    calls = []
    monkeypatch.setattr(core, "execute_instruction", calls.append)
    run_cli(document)
    assert calls == instructions
    assert not Path(".markai").exists()


def test_fenced_end_does_not_expose_definition_body(document):
    document.write_text(SYNC + "@ai:def /other\n```\n@ai:end\n```\n@ai: /sync\n@ai:end")
    assert parse_both(document) == ([], [])


def test_line_parser_recognizes_syntax_without_document_context():
    assert core.parse_instruction_line('@ai: /sync auto="true"') == {
        "command": "/sync",
        "attributes": {"auto": "true"},
    }
    for line in ("@ai:def /sync", "@ai:end", "@endai", "@ai: /sync\n@ai: /other"):
        assert core.parse_instruction_line(line) is None


@pytest.mark.parametrize("newline", ["\n", "\r\n", "\r"])
def test_literal_tabs_survive_markdown_conversion(document, newline):
    source = SYNC + '@ai: /sync label="two\twords"'
    document.write_bytes(source.replace("\n", newline).encode("utf-8"))
    instructions, remaining = parse_both(document)
    assert remaining == []
    assert instructions[0]["attributes"]["label"] == "two\twords"
    assert not Path(".markai").exists()


def test_inline_backticks_do_not_start_a_fence(document):
    prose = "```/sync``` runs the sync"
    document.write_text(SYNC + prose + "\n@ai: /sync")
    instructions, remaining = parse_both(document)
    assert remaining == [prose]
    assert instructions == [{"command": "/sync", "attributes": {"auto": "true"}}]
    assert not Path(".markai").exists()


def test_quoted_ignore_marker_is_data(document, monkeypatch):
    document.write_text(
        '@ai:def /show label="<!--ai-ignore"\n@ai:end\n'
        '@ai: /show value="a <!--ai-ignore b"\n' + SYNC + "@ai: /sync\n"
    )
    instructions, remaining = parse_both(document)
    assert remaining == []
    assert instructions == [
        {
            "command": "/show",
            "attributes": {"label": "<!--ai-ignore", "value": "a <!--ai-ignore b"},
        },
        {"command": "/sync", "attributes": {"auto": "true"}},
    ]
    calls = []
    monkeypatch.setattr(core, "execute_instruction", calls.append)
    run_cli(document)
    assert calls == instructions


@pytest.mark.parametrize("indent", ["    ", "\t", "  \t"])
def test_indented_code_does_not_define_or_invoke_commands(document, indent):
    example = "\n".join(indent + line for line in (SYNC + "@ai: /sync").splitlines())
    source = example + "\n\n@ai: /sync"
    document.write_text(source)
    assert parse_both(document) == ([], source.splitlines())
    html = Markdown(extensions=[MarkAIExtension()]).convert(source)
    assert "<pre><code>@ai:def /sync" in html
    assert "@ai:end\n@ai: /sync" in html
    run_cli(document)
    assert not Path(".markai").exists()


@pytest.mark.parametrize("fence", ["```", "~~~"])
def test_indented_fence_cannot_expose_an_example(document, fence):
    example = f"{fence}\n    {fence}\n@ai: /sync\n{fence}"
    document.write_text(SYNC + example)
    assert parse_both(document) == ([], example.splitlines())
    html = Markdown(extensions=[MarkAIExtension(), "fenced_code"]).convert(SYNC + example)
    assert f"<pre><code>    {fence}\n@ai: /sync" in html
    run_cli(document)
    assert not Path(".markai").exists()


def test_three_space_fence_closer_allows_following_command(document):
    example = "```\n@ai: /sync\n   ```"
    document.write_text(SYNC + example + "\n@ai: /sync")
    instructions, remaining = parse_both(document)
    assert remaining == example.splitlines()
    assert instructions == [{"command": "/sync", "attributes": {"auto": "true"}}]
