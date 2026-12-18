# MarkAI Reference Implementation

The `ma process` command and the Python-Markdown extension share a
[MarkAI v1.0](../../MARKAI_V1.0.md) document parser. Run
`ma process examples/test.ma` from the repository root to try it. This example
writes a timestamp to `.markai/LAST_SYNC.txt` in the working directory.

## Commands and definitions

```plaintext
@ai:def /sync auto="true"
@ai:end

@ai: /sync label="daily report"
```

A slash command needs an earlier, complete definition in the same document.
Bare invocations in older files need a definition added above them. Single-line
invocations need no terminator. The first valid definition wins. Definition
bodies are opaque and never execute, even when they contain instructions or
the definition has `auto="true"`.

Use `@ai:def` and `@ai:end` for new documents. The parser also accepts
`@ai:define` as used in [.markairules.ma](../../.markairules.ma) and the legacy
`@endai` as a closing line for a definition, setup or cmd block. A stray
terminator never becomes a command.

Attributes use double-quoted strings. Invocation parameters supplement the
definition. Definition values take precedence, including across `prio` and
`preempt`, `lock` and `locked`, and `sec` and `security`. Priority commands run
first in document order. Repeated keys or aliases on one line are invalid.

## Other directives

- `@ai:include=".markairules.ma"` yields an include instruction. The example
  executor logs the path without loading or running another file.
- `@ai:setup` and `@ai:cmd` take a JSON object followed by `@ai:end`. The
  object is available as `data` for plugins. The executor has no built-in
  handlers for these blocks.
- Backtick and tilde fences, lines indented by four or more columns, and
  `<!--ai-ignore ... ai-ignore-->` comments shield examples from processing.
  Fence delimiters allow up to three leading spaces. Ignore markers inside
  quoted directive values are literal text.
- Malformed directives and undefined commands produce line-numbered logging
  warnings and remain in the Markdown. Unclosed blocks shield the rest of the
  document. Parsing itself writes no files.

## Python API and testing

`ma.core.parse_instruction_line` checks standalone syntax only. Use
`ma.core.parse_markai_file` for document validation and instruction dictionaries.
`MarkAIExtension` stores equivalent `InstructionNode` objects on
`md.markai_instructions` with a list of `AttributeNode` objects per instruction.
Rendering removes recognized directives and complete valid blocks.

The reference executor demonstrates plugin hooks, ordering and timestamp
writes. Automatic scheduling, sync throttling, security enforcement and
persistent audit logs remain outside this implementation.

Run the suite from the repository root in a fresh virtual environment with
the Click version pinned in the lockfile.

```sh
python -m venv .venv
.venv/bin/python -m pip install -e . pytest click==8.1.8
.venv/bin/python -m pytest -q
```
