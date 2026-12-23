const examples = [
  {
    "title": "Versionshinweise",
    "filename": "release.md",
    "source": "# Release notes\n\nSearch now works offline.\n\n@ai:def /review\n@ai:end\n@ai: /review focus=\"clarity\"\n\nTry it in airplane mode.",
    "note": "Definiere /review, bevor du es aufrufst. Der Parser extrahiert die Anfrage. Für das Review wäre ein separates Tool zuständig.",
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
    "title": "JSON-Block",
    "filename": "guide.md",
    "source": "# Getting started\n\n@ai:cmd\n{\"task\": \"summarize\", \"words\": 50}\n@ai:end\n\nStart with the command line.",
    "note": "Ein cmd-Block enthält ein JSON-Objekt im Feld data der Anweisung.",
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
    "title": "Codeblöcke",
    "filename": "tutorial.md",
    "source": "# Include syntax\n\n```markdown\n@ai: include=\"example.ma\"\n```\n\n@ai: include=\"rules.ma\"",
    "note": "Beispiele in Codeblöcken bleiben im Markdown stehen. Der Parser erfasst das include außerhalb des Codeblocks, ohne die Datei zu öffnen.",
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
