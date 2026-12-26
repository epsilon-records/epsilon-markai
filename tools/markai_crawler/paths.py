# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
"""Repository path rules shared by scanning, configuration and validation."""

import re
import unicodedata
from functools import lru_cache

# The agent can only ever write prose formats, whatever the configuration says.
DOC_SUFFIXES = (".md", ".markdown", ".rst", ".adoc", ".ma")

# Files that steer agents, reviewers or this crawler. Hidden paths, which cover
# .github, .claude and .markai*, are refused separately.
_PROTECTED_NAMES = {
    "agents.md",
    "agents.override.md",
    "claude.md",
    "claude.local.md",
    "gemini.md",
    "skill.md",
    "copilot-instructions.md",
    "codeowners",
}
_PROTECTED_PARTS = {"workflows", "markai_crawler", "markai-crawler"}

_SECRET_NAMES = re.compile(
    r"""(?ix)
    \.env(\..+)? | .+\.env | \.?netrc | _netrc | \.npmrc | \.pypirc | \.pgpass | \.htpasswd
    | \.git-credentials | \.dockercfg | \.dockerconfigjson
    | id_(rsa|dsa|ecdsa|ed25519)(\..+)?
    | .+\.(pem|key|p12|pfx|jks|keystore|kdbx|ppk|asc|gpg|tfstate|tfvars|ovpn)
    | (.*[._-])?(secrets?|credentials?)(\.(json|ya?ml|toml|ini|txt|cfg|conf|properties|xml|csv))?
    | kubeconfig(\..+)? | service[-_]?account.*\.json
    """
)
_SECRET_DIRECTORIES = {".aws", ".ssh", ".gnupg", ".kube", ".secrets", "secrets"}
_EXAMPLE = re.compile(r"(?i)\.env\.(example|sample|template|dist)")


def path_problem(path):
    """Explain why a repository path is unsafe, or return None."""
    if not path or len(path.encode("utf-8", "surrogatepass")) > 1024:
        return "empty or overlong path"
    if any(unicodedata.category(c) in ("Cc", "Cf", "Cs", "Zl", "Zp") for c in path):
        return "path contains control or invisible characters"
    if path != unicodedata.normalize("NFC", path):
        return "path is not in normal form"
    if "\\" in path or ":" in path:
        return "path contains a backslash or colon"
    if path.startswith(("/", "~")):
        return "path is not relative to the repository"
    for part in path.split("/"):
        if part in ("", ".", ".."):
            return "path has an empty, . or .. component"
        if part != part.strip() or (part.endswith(".") and part.strip(".")):
            return "path component has leading or trailing space or dot"
        if part.lower() == ".git":
            return "path enters .git"
    return None


def protected_problem(path):
    """Explain why documentation edits must never touch this path."""
    parts = [part.lower() for part in path.split("/")]
    if any(part.startswith(".") for part in parts):
        return "hidden paths, including workflows and agent settings, are protected"
    if parts[-1] in _PROTECTED_NAMES:
        return "agent and review instruction files are protected"
    if any(part in _PROTECTED_PARTS for part in parts) or parts[-1].startswith("markai-crawler"):
        return "workflows and crawler files are protected"
    if not parts[-1].endswith(DOC_SUFFIXES):
        return "not a documentation file type"
    return None


def looks_secret(path):
    parts = path.split("/")
    if _EXAMPLE.fullmatch(parts[-1]):
        return False
    return bool(_SECRET_NAMES.fullmatch(parts[-1])) or any(
        part.lower() in _SECRET_DIRECTORIES for part in parts[:-1]
    )


@lru_cache(maxsize=1024)
def _glob(pattern):
    out = []
    i = 0
    while i < len(pattern):
        if pattern.startswith("**/", i) and (i == 0 or pattern[i - 1] == "/"):
            out.append("(?:[^/]+/)*")
            i += 3
        elif pattern[i:] == "**" and (i == 0 or pattern[i - 1] == "/"):
            out.append(".+")
            i += 2
        elif pattern[i] == "*":
            # Collapse runs so a hostile pattern cannot backtrack badly.
            while i < len(pattern) and pattern[i] == "*":
                i += 1
            out.append("[^/]*")
        else:
            out.append("[^/]" if pattern[i] == "?" else re.escape(pattern[i]))
            i += 1
    return re.compile("".join(out), re.DOTALL)


def matches(path, patterns):
    """Match with * inside one component and ** across components."""
    return any(_glob(pattern).fullmatch(path) for pattern in patterns)
