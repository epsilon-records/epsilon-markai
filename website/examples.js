const examples = [
  {
    "title": "Release notes",
    "filename": "release.md",
    "source": "# Release notes\n\nSearch now works offline.\n\n@ai:def /review\n@ai:end\n@ai: /review focus=\"clarity\"\n\nTry it in airplane mode.",
    "note": "Define /review before calling it. The parser extracts the request. A separate tool would perform the review.",
    "instructions": [
      {
        "command": "/review",
        "attributes": {
          "focus": "clarity"
        }
      }
    ],
    "prose": "# Release notes\n\nSearch now works offline.\n\n\nTry it in airplane mode."
  },
  {
    "title": "JSON block",
    "filename": "guide.md",
    "source": "# Getting started\n\n@ai:cmd\n{\"task\": \"summarize\", \"words\": 50}\n@ai:end\n\nStart with the command line.",
    "note": "A cmd block carries a JSON object in the instruction’s data field.",
    "instructions": [
      {
        "command": "cmd",
        "attributes": {},
        "data": {
          "task": "summarize",
          "words": 50
        }
      }
    ],
    "prose": "# Getting started\n\n\nStart with the command line."
  },
  {
    "title": "Code fences",
    "filename": "tutorial.md",
    "source": "# Include syntax\n\n```markdown\n@ai: include=\"example.ma\"\n```\n\n@ai: include=\"rules.ma\"",
    "note": "Fenced examples stay in the Markdown. The parser records the include outside the fence without opening the file.",
    "instructions": [
      {
        "command": "include",
        "attributes": {
          "include": "rules.ma"
        }
      }
    ],
    "prose": "# Include syntax\n\n```markdown\n@ai: include=\"example.ma\"\n```\n\n"
  }
];
