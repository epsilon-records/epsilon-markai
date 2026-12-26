# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
"""Find credentials in text. Findings name the rule and line, never the value."""

import re

_STRONG = {
    "private-key": r"-----BEGIN (?:[A-Z]+ )*PRIVATE KEY(?: BLOCK)?-----",
    "aws-access-key": r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b",
    "github-token": r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{40,})",
    "gitlab-token": r"\bglpat-[A-Za-z0-9_-]{20,}",
    "anthropic-key": r"\bsk-ant-[A-Za-z0-9_-]{20,}",
    "openrouter-key": r"\bsk-or-[A-Za-z0-9_-]{20,}",
    "openai-key": r"\bsk-(?:proj-|svcacct-)?[A-Za-z0-9_-]{32,}",
    "stripe-key": r"\b[rs]k_live_[A-Za-z0-9]{20,}",
    "slack-token": r"\bxox[abeoprs]-[A-Za-z0-9-]{10,}",
    "google-key": r"\bAIza[0-9A-Za-z_-]{35}",
    "npm-token": r"\bnpm_[A-Za-z0-9]{36}\b",
    "jwt": r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}",
    "url-password": r"\b[a-z][a-z0-9+.-]{1,20}://[^\s:/@<>\"'{}$]{1,80}:"
    r"[^\s/@<>\"'{}$*]{6,80}@[\w.-]+",
}
# Too noisy to hide a file from the agent, but reason enough to refuse an edit.
_ASSIGNMENT = (
    r"(?i)\b[\w-]{0,40}(?:password|passwd|secret|token|api[_-]?key)[\"']?\s*[:=]\s*"
    r"[\"']?(?=[A-Za-z0-9+/_=-]*[0-9])(?=[A-Za-z0-9+/_=-]*[A-Za-z])[A-Za-z0-9+/_=-]{16,}"
)
_STRONG = {name: re.compile(pattern) for name, pattern in _STRONG.items()}
_ALL = {**_STRONG, "assigned-secret": re.compile(_ASSIGNMENT)}


def find_secrets(text, strict=False):
    """Return (rule, line) pairs. Strict adds the noisier assignment rule."""
    found = []
    for name, pattern in (_ALL if strict else _STRONG).items():
        found.extend(
            (name, text.count("\n", 0, match.start()) + 1) for match in pattern.finditer(text)
        )
    return found


def redact(text, known=()):
    """Remove credential values before text reaches a log, report or GitHub."""
    text = str(text)
    for value in known:
        if value:
            text = text.replace(value, "[redacted]")
    for name, pattern in _ALL.items():
        text = pattern.sub(f"[redacted {name}]", text)
    return text
