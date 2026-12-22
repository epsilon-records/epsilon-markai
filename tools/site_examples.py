"""Regenerate the static site examples with the repository parser."""
import json
from pathlib import Path

from ma.parser import parse_document

examples = [
    ("Release notes", "release.md", """# Release notes

Search now works offline.

@ai:def /review
@ai:end
@ai: /review focus="clarity"

Try it in airplane mode.""",
     "Define /review before calling it. The parser extracts the request. A separate tool would perform the review."),
    ("JSON block", "guide.md", """# Getting started

@ai:cmd
{"task": "summarize", "words": 50}
@ai:end

Start with the command line.""",
     "A cmd block carries a JSON object in the instruction’s data field."),
    ("Code fences", "tutorial.md", """# Include syntax

```markdown
@ai: include="example.ma"
```

@ai: include="rules.ma" """.rstrip(),
     "Fenced examples stay in the Markdown. The parser records the include outside the fence without opening the file."),
]


def render():
    rows = []
    for title, filename, source, note in examples:
        instructions, remaining = parse_document(source.splitlines(keepends=True))
        if len(instructions) != 1:
            raise ValueError(f"Expected one instruction in {filename}")
        rows.append(dict(title=title, filename=filename, source=source, note=note,
                         instructions=instructions, prose="".join(remaining)))
    return "const examples = " + json.dumps(rows, indent=2, ensure_ascii=False) + ";\n"


if __name__ == "__main__":
    target = Path(__file__).resolve().parents[1] / "website" / "examples.js"
    target.write_text(render(), encoding="utf-8")
