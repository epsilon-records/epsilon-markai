# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
"""Decide whether proposed edits may reach a pull request."""

import html
import re

from markai_crawler.instructions import locked_directives
from markai_crawler.secretscan import find_secrets

REGULAR = ("100644", "100755")
_HOST = r"(?:[^\s/@?#]*@)?([^\s/:?#)\]>\"'`]+)"
_URL_HOSTS = (
    re.compile(r"(?i)\b[a-z][a-z0-9+.-]*://" + _HOST),
    # Protocol-relative links. The dot separates them from code comments.
    re.compile(r"(?<![:/\w])//(?=[^\s/]*\.)" + _HOST),
)


class Rejected(ValueError):
    """The whole proposal is discarded."""


def url_hosts(text):
    text = html.unescape(text)
    return {host.lower().rstrip(".") for pattern in _URL_HOSTS for host in pattern.findall(text)}


def _check_location(path, modes):
    if path in modes:
        if modes[path] not in REGULAR:
            raise Rejected("target is a symlink, submodule or other special entry")
        if modes[path] != "100644":
            raise Rejected("target is an executable file")
        return
    parts = path.split("/")
    for depth in range(1, len(parts)):
        if "/".join(parts[:depth]) in modes:
            raise Rejected("a parent of the target is a file, symlink or submodule")
    if any(existing.startswith(path + "/") for existing in modes):
        raise Rejected("target is a directory")
    folded = path.casefold()
    if any(existing.casefold() == folded for existing in modes):
        raise Rejected("target differs from an existing path only by case")


def check_file(path, old, new, allows, scan, limits, known_hosts):
    """Validate one file's complete new content against its previous content."""
    if problem := allows(path):
        raise Rejected(problem)
    _check_location(path, scan.modes)
    if path in scan.modes and path not in scan.files:
        raise Rejected("target was skipped while scanning")
    if "\0" in new or any(0xD800 <= ord(c) <= 0xDFFF for c in new):
        raise Rejected("content is not plain text")
    if len(new.encode("utf-8")) > limits.file_bytes:
        raise Rejected("file is too large")
    if not new.strip():
        raise Rejected("edit empties the file")
    if locked_directives(new) != locked_directives(old):
        raise Rejected("a locked instruction would change")
    before = set(old.splitlines())
    added = "\n".join(line for line in new.splitlines() if line not in before)
    # Scan the full text too, in case a secret spans old and new lines.
    if find_secrets(added, strict=True) or find_secrets(new):
        raise Rejected("content looks like it contains a credential")
    if strange := url_hosts(added) - known_hosts:
        raise Rejected(f"links to a host the repository does not use: {min(strange)[:80]}")


def apply_edits(proposal, files, allows, scan, limits, known_hosts):
    """Return {path: new text} for a proposal, or raise Rejected.

    files holds the current contents, including earlier passes of this run.
    """
    changed = {}
    for edit in proposal.edits:
        path = edit.path
        if problem := allows(path):
            raise Rejected(problem)
        _check_location(path, scan.modes)
        current = changed.get(path, files.get(path))
        if edit.old_text == "":
            if current is not None or path in scan.modes:
                raise Rejected("old_text is empty but the file exists")
            changed[path] = edit.new_text
        elif current is None:
            raise Rejected("the file to edit does not exist")
        elif current.count(edit.old_text) != 1:
            raise Rejected("old_text does not occur exactly once")
        else:
            changed[path] = current.replace(edit.old_text, edit.new_text)
        # Stop early so repeated edits cannot grow a file without bound.
        if len(changed[path]) > limits.file_bytes:
            raise Rejected("file is too large")
    changed = {p: text for p, text in changed.items() if text != files.get(p)}
    for path, text in changed.items():
        check_file(path, files.get(path, ""), text, allows, scan, limits, known_hosts)
    return changed


def check_totals(original, final, limits):
    """Limit the size of the pull request as a whole."""
    if len(final) > limits.files:
        raise Rejected("too many files changed")
    size = 0
    for path, text in final.items():
        before = set(original.get(path, "").splitlines())
        after = set(text.splitlines())
        size += sum(len(line.encode("utf-8")) + 1 for line in before ^ after)
    if size > limits.changed_bytes:
        raise Rejected("too much text changed")
