# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
"""Shared MarkAI v1 document parser. Parsing never executes instructions."""

import json
import logging
import re
from collections.abc import Iterable

_ALIASES = {"prio": "preempt", "lock": "locked", "sec": "security"}
_COMMAND = re.compile(r"/[\w-]+")
_ATTRIBUTE = re.compile(r'\s+([\w-]+)\s*=\s*"([^"]*)"')
_INCLUDE = re.compile(r'include\s*=\s*"([^"]+\.ma)"')
_BLOCK = re.compile(r"(def|define|setup|cmd)\b(.*)")
_FENCE = re.compile(r"`{3,}(?=[^`]*$)|~{3,}")
_CODE_INDENT = re.compile(r" {4}| {0,3}\t")
_QUOTED_VALUE = re.compile(r'"[^"]*"')
_IGNORE_MARKER = re.compile(r"<!--ai-ignore|ai-ignore-->")


def _command(text: str):
    match = _COMMAND.match(text)
    if not match:
        return None
    attributes = {}
    pos = match.end()
    while pos < len(text):
        attr = _ATTRIBUTE.match(text, pos)
        if not attr or attr[1] in attributes:
            return None
        attributes[attr[1]] = attr[2]
        pos = attr.end()
    if any(short in attributes and long in attributes for short, long in _ALIASES.items()):
        return None
    return {"command": match[0], "attributes": attributes}


def parse_instruction_line(line: str):
    """Recognize standalone syntax. Definition lookup requires a document."""
    line = line.strip()
    if not line.startswith("@ai:") or "\n" in line or "\r" in line:
        return None
    text = line[4:].strip()
    if include := _INCLUDE.fullmatch(text):
        return {"command": "include", "attributes": {"include": include[1]}}
    return _command(text)


def _directives(lines):
    """Yield candidate lines outside code fences and ai-ignore comments."""
    fence = None
    ignoring = False
    for index, line in enumerate(lines):
        # Four columns of indentation also disqualify a closing fence.
        if not ignoring and _CODE_INDENT.match(line):
            continue
        text = line.strip()
        if fence:
            if len(text) >= len(fence) and not text.strip(fence[0]):
                fence = None
        elif not ignoring and (opener := _FENCE.match(text)):
            fence = opener[0]
        else:
            # Attribute values are data, even when they contain comment markers.
            directive = text.startswith("@ai:")
            visible = _QUOTED_VALUE.sub(" ", text) if directive else text
            if ignoring or "<!--ai-ignore" in visible:
                # A comment can close and another can open on the same line.
                for marker in _IGNORE_MARKER.finditer(visible):
                    ignoring = marker[0] == "<!--ai-ignore"
            elif directive or text == "@endai":
                yield index, text


def _block_end(directives):
    # Even malformed or nested blocks must not expose their bodies as commands.
    depth = 1
    for index, text in directives:
        if text in ("@ai:end", "@endai"):
            depth -= 1
            if depth == 0:
                return index
        elif _BLOCK.fullmatch(text[4:].strip()):
            depth += 1
    return None


def _register_definition(args, definitions, line):
    definition = _command(args.strip())
    if not definition or not args.startswith((" ", "\t")):
        logging.warning("Line %d: invalid definition", line)
        return False
    name = definition["command"]
    if name in definitions:
        logging.warning("Line %d: duplicate definition for %s", line, name)
        return False
    definitions[name] = definition["attributes"]
    return True


def _resolve(text, definitions, line):
    instruction = parse_instruction_line(text)
    if not instruction:
        logging.warning("Line %d: malformed or unmatched directive", line)
        return None
    name = instruction["command"]
    if name == "include":
        return instruction
    if name not in definitions:
        logging.warning("Line %d: undefined command %s", line, name)
        return None

    # Preserve the definition's spelling and value even across aliases.
    attrs = instruction["attributes"]
    defaults = definitions[name]
    for short, long in _ALIASES.items():
        if short in defaults or long in defaults:
            attrs.pop(short, None)
            attrs.pop(long, None)
    attrs.update(defaults)
    return instruction


def parse_document(source: Iterable[str]):
    """Return executable instructions and the remaining Markdown lines."""
    located, remaining = locate_directives(source)
    return [item for kind, item, _, _ in located if kind == "instruction"], remaining


def locate_directives(source: Iterable[str]):
    """Parse a document and keep the position of every accepted directive.

    Return (located, remaining). Each located entry is (kind, item, first, last)
    with kind "definition" or "instruction" and 1-based inclusive line numbers.
    """
    lines = list(source)
    directives = _directives(lines)
    located = []
    definitions = {}
    remaining = []
    cursor = 0

    for start, text in directives:
        end = start
        if block := _BLOCK.fullmatch(text[4:].strip()):
            kind, args = block.groups()
            end = _block_end(directives)
            if end is None:
                logging.warning("Line %d: missing @ai:end", start + 1)
                break
            if kind in ("def", "define"):
                if not _register_definition(args, definitions, start + 1):
                    continue
                kind, item = "definition", _command(args.strip())
            else:
                try:
                    data = json.loads("\n".join(lines[start + 1 : end]))
                except (ValueError, RecursionError):
                    logging.warning("Line %d: invalid JSON", start + 1)
                    continue
                if args or not isinstance(data, dict):
                    logging.warning("Line %d: expected %s object", start + 1, kind)
                    continue
                item = {"command": kind, "attributes": {}, "data": data}
                kind = "instruction"
        else:
            kind, item = "instruction", _resolve(text, definitions, start + 1)
            if not item:
                continue

        located.append((kind, item, start + 1, end + 1))
        remaining.extend(lines[cursor:start])
        cursor = end + 1

    remaining.extend(lines[cursor:])
    return located, remaining
