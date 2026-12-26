# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
"""Regenerate the static site examples with the repository parser."""

import json
from pathlib import Path

from ma.parser import parse_document

ROOT = Path(__file__).resolve().parents[1]

examples = [
    (
        "release",
        "release.md",
        """# Release notes

Search now works offline.

@ai:def /review
@ai:end
@ai: /review focus="clarity"

Try it in airplane mode.""",
    ),
    (
        "json",
        "guide.md",
        """# Getting started

@ai:cmd
{"task": "summarize", "words": 50}
@ai:end

Start with the command line.""",
    ),
    (
        "fences",
        "tutorial.md",
        """# Include syntax

```markdown
@ai: include="example.ma"
```

@ai: include="rules.ma" """.rstrip(),
    ),
]


def render(lang="en"):
    messages = json.loads((ROOT / f"tools/site/messages/{lang}.json").read_text(encoding="utf-8"))
    rows = []
    for key, filename, source in examples:
        instructions, remaining = parse_document(source.splitlines(keepends=True))
        if len(instructions) != 1:
            raise ValueError(f"Expected one instruction in {filename}")
        rows.append(
            {
                "title": messages[f"example_{key}_title"],
                "filename": filename,
                "source": source,
                "note": messages[f"example_{key}_note"],
                "instructions": instructions,
                "prose": "".join(remaining),
            }
        )
    return "const examples = " + json.dumps(rows, indent=2, ensure_ascii=False) + ";\n"


if __name__ == "__main__":
    for lang, folder in (("en", ""), ("nl", "nl/"), ("de", "de/")):
        (ROOT / f"website/{folder}examples.js").write_text(render(lang), encoding="utf-8")
