# MarkAI replacement specification

Rebuild the local reference implementation at `origin/main` commit `b6ad61892b4ea1e1cd5bdea82e58a5c449e85ba1`. Reproduce the observable contracts below even where the language proposals describe more automation. The deliverables are the importable Python package, terminal commands, Python-Markdown integration and independent VS Code extension. Users can extract instructions without running them, render the remaining prose, or explicitly process a document with trusted local hooks. Only one built-in operation writes state.

## Scope and evidence

- `tools/ma/README.md`, `tools/ma/tests/test_markai.py` and commits `eaef053`, `91493cf`, `8b6112d` establish shared parsing, recovery and protection of Markdown examples. Use one parser for both consumers. Never execute while scanning.
- Keep `README.md`, `MARKAI_V1.0.md`, `MARKAI_V1.1.md` and the historical `rfcs/RFC_MARKAI-0001.txt` through `-0007.txt` and `rfcs/RFC_MARKAI_SPEC.txt` (1.3.0) as design history. The implemented subset includes slash syntax, annotation filtering, definition precedence and priority ordering. There is no automatic scheduling, interval check, prompt policy enforcement, recursive loading, dynamic command generation, lock or security enforcement, audit store, remote API, authentication, response processing or network middleware. Those would require separate designs and, for remote work, external services and credentials. `tools/markai_crawler/` is one such separate design. It has its own [README](tools/markai_crawler/README.md), reuses only the parser and changes nothing described here. Local plugin callbacks are described below.
- No application configuration files, environment variables, secrets, account setup, background processes or database are required. No implicit discovery of repository rules or plugins. Preserve existing documents and licenses. No service deployment is part of parity.

## Terminal workflows

Evidence in `pyproject.toml`, `tools/ma/markai_cli/{__main__,main}.py` and `tools/ma/core.py`.

Expose `ma` via `ma.markai_cli.main:app` (default Typer group). `python -m ma.markai_cli` calls the same app. Preserve framework help, completion options and usage errors. No arguments on these paths gives group usage/help (Click 8.1.8), without entering the prompt.

- `ma version` prints `MarkAI Reference Implementation v1.0` plus newline to stdout, exit 0.
- `ma process FILE` takes one required existing readable Path, help `Path to the MarkAI file to process`. Accept relative or absolute paths and any suffix. Missing argument, nonexistent or rejected unreadable path, extra arguments and unknown subcommands give Typer usage errors on stderr and exit 2. Directory paths can pass validation and fail on open.
- At main module import call Python logging basicConfig at INFO with `%(levelname)s: %(message)s` (default stderr, respects existing handlers). Log INFO `Processing file: {file}`, read and parse, then INFO `Found {N} MarkAI instructions.` before plugins. Process even an empty list. No rendered output or stdout report. Warnings, handled read failures, plugin and dispatch errors still permit exit 0. Check logs for failures.
- `python -m ma.markai_cli.main` with arguments runs the app. With none, call `interactive_prompt()`. Print `Entering MarkAI prompt mode. Type 'help' for commands, or 'exit' to quit.` and repeatedly read `ma> ` including the trailing space. Strip input, skip empty strings. Case-insensitive `help` prints `Available commands: /sync, /update_model, /format_json, /consciousness, help, exit`. Case-insensitive `exit` or `quit` prints `Exiting prompt mode.` and ends. EOF or KeyboardInterrupt during the loop does the same with a leading newline. Every other input is the entire case-sensitive command in a singleton list with empty attributes. Bypass definition lookup and tokenization. Thus `/sync` writes, while `/sync auto="true"` is unknown.

## Shared parsing contract

Evidence in `tools/ma/parser.py` and `tools/ma/core.py`. Use Python string and regex semantics with Unicode and case-sensitive matching.

- `ma.core.parse_markai_file(file_path: pathlib.Path)` opens UTF-8 text with universal newlines, materializes the whole document, returns only the instruction list. On OSError or UnicodeError log ERROR `Error reading {file_path}: {error}` and return `[]`, even if the prefix was valid.
- `ma.parser.parse_document(source: Iterable[str])` takes physical lines, returns `(instructions, remaining)`, both lists in source order. Retain original strings, whitespace and any supplied line endings in remaining. Use fresh definitions and scanning state per call.
- `ma.parser.locate_directives(source)` is the same scan with positions. It returns `(located, remaining)`, where each entry is `(kind, item, first, last)`, kind is `"definition"` or `"instruction"` and the line numbers are 1-based and inclusive. `parse_document` returns its instructions.
- `ma.parser.parse_instruction_line(line)`, also available via `ma.core`, strips the line, rejects embedded CR/LF, requires literal leading `@ai:` and strips the rest. Return a slash or include dictionary on full syntax match, otherwise None, without warnings, Markdown checks or definition lookup. Blocks and terminators never match this API.

### Selecting candidate lines

Start outside fences and ignore regions. In order for each physical line, numbered from 1:

1. Unless ignoring, skip lines beginning with four spaces or zero through three spaces then a tab, even as fence closers. Use stripped text for further tests.
2. Inside a fence, close only on a line entirely of the opening character, at least as long as its opening run. Consume this line for scanning. Outside a fence and unless ignoring, a leading run of at least three tildes opens one regardless of suffix. A leading run of at least three backticks opens one only if the suffix contains no backtick. Track the full run length. An inline backtick example with closing ticks on the same line cannot open one.
3. Otherwise, only on lines starting with `@ai:`, mask each complete double-quoted span for comment detection. If already ignoring or the visible text contains `<!--ai-ignore`, scan visible `<!--ai-ignore` and `ai-ignore-->` markers left to right, setting a single boolean on and off respectively. Skip the entire line including any closer. Unclosed fences and comments silently protect through EOF.
4. Yield only stripped lines beginning with `@ai:` or exactly `@endai`. Other text stays ordinary Markdown. This is a line scanner with no general Markdown nesting or HTML comment semantics.

### Syntax, state transitions and recovery

After the prefix, strip surrounding whitespace. For a slash command consume `/[\w-]+` followed by zero or more contiguous matches of `\s+([\w-]+)\s*=\s*"([^"]*)"` to exhaustion. Values are literal strings including spaces, tabs and empty values. No escapes, trailing comments or unquoted values. Reject repeated keys and any pair of equivalent keys on one line. The pairs are `prio/preempt`, `lock/locked`, `sec/security`. Preserve spelling.

- A block begins on full match of `(def|define|setup|cmd)\b(.*)` against the stripped payload. Find its end **before validating**. Count nested candidate openers by the same pattern, decrement only for exact stripped lines `@ai:end` or `@endai`, stop at depth zero. Shielded end markers do nothing. Never independently process interior directives. On EOF warn `missing @ai:end`, retain the entire unfinished block and stop scanning.
- For `def` or `define`, require the captured suffix to begin with space or tab and parse its stripped content as a slash command. Store just its header attributes under that name for subsequent lines. Ignore the body completely. Emit no instruction even for `auto="true"`. Warn `invalid definition` on bad headers or `duplicate definition for {name}` for a subsequent valid definition. First valid definition wins.
- For `setup` or `cmd`, decode the original body lines joined with LF using Python json.loads defaults. ValueError (including integer limits) or RecursionError gives `invalid JSON`. After decoding, any header suffix or non-dict result gives `expected {kind} object`. Success yields e.g. `{"command":"cmd","attributes":{},"data":{"nested":[1,true]}}` in JSON notation, using native Python types in memory.
- Otherwise use the standalone parser. Full match `include\s*=\s*"([^"]+\.ma)"` yields e.g. `{"command":"include","attributes":{"include":"other.ma"}}` independent of definitions and file existence. Syntax failure including stray closers gives `malformed or unmatched directive`. A syntactically valid slash call without an earlier definition gives `undefined command {name}`, including built-ins.
- For a defined call start with the invocation's ordered attributes. For each alias pair present in the definition delete both spellings from the invocation. Then apply Python dict.update with definition attributes, overwriting exact conflicts. Emit `{"command":"/name","attributes":{...}}` with no data field. Single-line calls require no closer.

Prefix all parser warnings with `Line {N}: ` at WARNING level using the opening or offending line. Remove only successful directive lines and entire successful blocks including delimiters from remaining. Keep rejected blocks intact, resume after their matching ends, and keep skipped examples, warnings' source lines, prose and blank lines. Never mutate the input file.

## Rendering

In `ma.markai_cli.main`, expose `makeExtension(**kwargs)` returning `MarkAIExtension(**kwargs)`. Its `extendMarkdown(md)` registers itself and `MarkAIPreprocessor(md)` under `markai_preprocessor` at priority 31 before NormalizeWhitespace at 30. In `run(lines)`, if any CR occurs, join with LF, replace CRLF then lone CR with LF and split on LF. Parse before tabs expand. Return remaining lines and replace `md.markai_instructions` on every run with matching nodes in document order. Only rely on this field after the hook runs.

```python
from markdown import Markdown
from ma.markai_cli.main import MarkAIExtension
md = Markdown(extensions=[MarkAIExtension(), "fenced_code"])
html = md.convert('@ai:def /show\n@ai:end\nHello\n@ai: /show a="b"')
assert html == "<p>Hello</p>"
node, = md.markai_instructions
assert (node.command, node.attributes[0].key, node.attributes[0].value, node.data) == ("/show", "a", "b", None)
```

Use mutable `InstructionNode(command, attributes, data=None)` with a list of `AttributeNode(key, value)` in dict order. Expose constructor fields directly. Example repr is `InstructionNode(command=/show, attributes=[AttributeNode(key=a, value=b)])`. No processing hooks or executor run during rendering. Normal Markdown extensions determine HTML for retained text.

## Processing, permissions and persistence

Evidence in `tools/ma/plugins.py` and `tools/ma/core.py`. Provide `ma.plugins.Plugin` with identity `pre_process(instructions)` and no-op `on_instruction(instruction)`, `post_process(instructions)`. A PluginManager starts with empty `.plugins`. Its `register(plugin)` appends even duplicates and logs INFO `Registered plugin: {class_name}`. Use one module-global `ma.core.plugin_manager`. For example:

```python
from ma import core
from ma.plugins import Plugin
seen = []
class Trace(Plugin):
    def on_instruction(self, instruction):
        seen.append(instruction["command"])
core.plugin_manager.register(Trace())
core.process_instructions([{"command": "/a", "attributes": {}},
                           {"command": "/b", "attributes": {"prio": "true"}}])
assert seen == ["/b", "/a"]
```

`process_instructions(instructions)` returns None. Run each phase in registration order.

1. `execute_pre_process` chains each pre_process result or the previous list when falsey (including an empty replacement). Preserve in-place edits.
2. Stable partition the resulting list into priority then ordinary items. Priority requires `attributes.get("preempt", attributes.get("prio")) == "true"`. For each item call `execute_on_instruction` then `execute_instruction(instr)`. The hook sees the same mutable dict and can change execution after ordering. Ignore its return.
3. Call `execute_post_process` once with the post-preprocessing list in its original list order including mutations, even for empty input. Ignore post hook returns.

Catch Exception per callback, log ERROR `Error in plugin {class_name} {hook_name}: {error}` and continue. Catch Exception around each dispatch, log ERROR `Error executing command {command}: {error}` (insert `preempt ` before `command` for priority items), continue. No rollback or validation of plugin replacement types. Failures during partitioning can propagate.

Dispatch logs INFO `Executing command '{command}' with attributes {attributes}` using Python dict display, defaulting missing command to empty string and attributes to empty dict. Then follow this table. All messages are INFO.

| Command                                 | Behavior and message                                                                                                                                                                                                                                      |
| --------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `/sync`                                 | Create `.markai` under process **working directory** with exist_ok. Compute local naive datetime.now().isoformat(), overwrite `.markai/LAST_SYNC.txt` as UTF-8 text with `Last sync: {timestamp}\n` (final newline), log `Sync performed at {timestamp}`. |
| `/update_model`                         | If locked (fallback lock) equals string `true`, log `Executing locked update model command (immutable).` Else `Updating model.`                                                                                                                           |
| `/format_json`                          | `Formatting JSON as per instruction.`                                                                                                                                                                                                                     |
| `/consciousness`                        | `Executing preemptive consciousness command.` Priority still depends on attributes.                                                                                                                                                                       |
| `include`                               | `Including external file: {include}` using the attribute or empty string. No file access.                                                                                                                                                                 |
| Everything else including setup and cmd | `Unrecognized command '{command}'. No action taken.`                                                                                                                                                                                                      |

Only sync has a built-in effect beyond logs. Every call writes without reading previous state, locking or throttling. Concurrent writes can race. Use a trusted working directory with ordinary user permissions to create and overwrite the target. Normal filesystem symlink behavior applies. Plugins run with host privileges. Logs expose attribute values, so keep secrets out of documents. No separate authorization layer or sandbox.

## Independent editor extension

Use `vscode-extension/package.json` and `extension.js`. Package `natehouk.markai` 1.0.0, display name MarkAI Extension, category AI, VS Code engine `^1.60.0`, CommonJS entry `./extension.js`, host-provided `vscode`, no npm runtime dependencies. Retain `images/icon.png` (192×192 RGBA), README and MIT license from this directory. Activate on `onCommand:markai.checkpoint`. Contribute palette command `MarkAI: Checkpoint`, ID `markai.checkpoint`, source binding `ctrl+shift+s` when `editorTextFocus`. In activate(context) register the command and push its disposable to context.subscriptions. Each invocation calls window.showInformationMessage with exactly `MarkAI Checkpoint Command triggered!`. Export empty deactivate(). No save, terminal, Git or Python operation.

For local verification open `vscode-extension/` as extension project and launch an Extension Development Host (F5) or use `code --extensionDevelopmentPath="$PWD/vscode-extension"` from root. A compatible editor is external. For packaging use external VSCE (`vsce package` in the extension directory, choose a distinct output via `--out`). Preserve the historical `vscode-extension/markai-1.0.0.vsix`. Its embedded `extension/extension.js` matches source but `extension/package.json` lacks keybindings. Installing that archive via Install from VSIX provides the palette command only. Verify the shortcut against source, accounting for editor binding conflicts.

## Local build and migration

Root `pyproject.toml` packages `ma` from `tools` as MIT distribution `markai` 1.0.0-alpha.1 via poetry.core.masonry.api (poetry-core >=1.0.0). Python ^3.11, prefer 3.11.9 per `.python-version`. Root `poetry.lock` pins Typer 0.9.4 (^0.9.0), Markdown 3.7 (^3.7), Click 8.1.8, typing-extensions 4.12.2 and conditional colorama 0.4.6. Use root metadata over the separate `tools/ma/poetry.lock`. With Poetry and available packages run from root:

```sh
poetry install
poetry build
poetry run ma version
poetry run ma process examples/test.ma
```

For tests use a fresh environment with pytest separately supplied per `tools/ma/README.md`:

```sh
python -m venv .venv
.venv/bin/python -m pip install -e . pytest click==8.1.8
.venv/bin/python -m pytest -q
```

Keep the console entry, imports, existing work directories and timestamp path across upgrades. Back up the timestamp before running examples if needed. No schema migration. For older bare calls add an earlier complete definition in each document. Use `@ai:def` and `@ai:end` for new files, retain legacy spellings on read. Review duplicate keys, alias conflicts and definitions overriding call values. Fence illustrative commands. Compare extracted instructions before enabling writes. Roll back by restoring the prior package, documents and any saved timestamp. No background cleanup required.

## Acceptance checks

Use a fresh temporary working directory per case, input paths elsewhere, empty plugin registry unless specified. Compare dictionaries with Markdown nodes converted back to dicts, omitting None data. Run `tools/ma/tests/test_markai.py` and supplement with these checks.

- [ ] `examples/test.ma` yields exactly `[{"command":"/sync","attributes":{"auto":"true"}},{"command":"/update_model","attributes":{"locked":"true"}}]`. Parsing creates nothing. With core datetime frozen at local midnight 2025-01-02, processing reports 2, writes `Last sync: 2025-01-02T00:00:00` plus newline and logs the locked branch. Replace the directory with a regular file in a separate fixture and verify ERROR then locked branch, exit 0.
- [ ] Parse `MARKAI_V1.0.md` and `.markairules.ma` individually. Both yield zero instructions, no per-item hooks or writes. The former retains every line.
- [ ] Feed the following lines without trailing blank lines to parse_document.

```text
Before
@ai: /a
@ai:define /a lock="true"
@ai: /a
@endai
@ai:cmd
[]
@ai:end
@ai: /a locked="false" label="two words"
After
```

Expect warnings `Line 2: undefined command /a` and `Line 6: expected cmd object`, retained lines 1, 2, 6–8 and 10, exactly `[{"command":"/a","attributes":{"label":"two words","lock":"true"}}]`. Removing line 8 shields the rest and leaves zero instructions. Replacing line 7 with malformed, excessively deep or oversized-integer JSON must allow the later call and warn invalid JSON where Python limits apply.

- [ ] Repeat valid calls with LF, CRLF and CR, quoted tabs and literal ignore markers. Verify both adapters preserve values. Four-space and tab indentation shield calls. A three-space closer ends a fence, a four-space or too-short closer keeps subsequent calls shielded. Duplicate definitions keep first defaults. Duplicate keys, same-line alias pairs and unmatched terminators stay in prose.
- [ ] Verify prompt help, exit, version and bad paths. Invalid UTF-8 after valid directives yields zero and no partial writes. Verify stable priority, callback failure isolation and post order with recording plugins. Check the Markdown and plugin snippets above independently.
- [ ] Invoke the editor command twice and expect one notification per invocation and unchanged files. Check archive and source binding differences separately.
