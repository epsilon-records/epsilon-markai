const examples = [
  {
    "title": "Releasenotes",
    "filename": "release.md",
    "source": "# Release notes\n\nSearch now works offline.\n\n@ai:def /review\n@ai:end\n@ai: /review focus=\"clarity\"\n\nTry it in airplane mode.",
    "note": "Definieer /review voordat je het aanroept. De parser extraheert het verzoek. Een aparte tool zou de review uitvoeren.",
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
    "title": "JSON-blok",
    "filename": "guide.md",
    "source": "# Getting started\n\n@ai:cmd\n{\"task\": \"summarize\", \"words\": 50}\n@ai:end\n\nStart with the command line.",
    "note": "Een cmd-blok bevat een JSON-object in het veld data van de instructie.",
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
    "title": "Codeblokken",
    "filename": "tutorial.md",
    "source": "# Include syntax\n\n```markdown\n@ai: include=\"example.ma\"\n```\n\n@ai: include=\"rules.ma\"",
    "note": "Voorbeelden in codeblokken blijven in de Markdown staan. De parser registreert de include buiten het codeblok zonder het bestand te openen.",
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
