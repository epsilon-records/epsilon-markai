# RSI self-improvement inbox

`python -m rsi` reads real failures from GitHub Actions and Orca, collapses
them into one entry per recurring signature, scores each entry in the open, and
routes it to a target and an action. It files a proposal with evidence, blast
radius and rollback, and hands remediation to item 736 and approval to item 897. It never opens a pull request and never merges. See
[DESIGN.md](DESIGN.md) for the design and the audit trail.

## Commands

```sh
PYTHONPATH=tools python3 -m rsi ingest            # read the sources, append events
PYTHONPATH=tools python3 -m rsi list              # deduped entries
PYTHONPATH=tools python3 -m rsi score             # ranked entries
PYTHONPATH=tools python3 -m rsi route             # target and action per entry
PYTHONPATH=tools python3 -m rsi demo              # whole loop, writes one proposal
```

Every command takes `--json`. `--config PATH` selects another configuration
(default [config/rsi.toml](config/rsi.toml)) and `--store PATH` overrides the
store. `demo --ingest` ingests first; `demo --execute-approval` actually files
the interim Orca item (the default only builds the command).

`ingest` runs `gh` and `orca`, so it needs their logins. `list`, `score`,
`route` and `demo` run on the committed store with no network and no
credentials.

## Configuration

The config is TOML, validated strictly; an unknown key is an error. It lists
the repositories to watch, the Orca command, the score tables, the ordered
routes and the two integration adapter names. No secret belongs in it: the
adapters use the existing `gh` and `orca` logins and refer to a secret by name
only.

## Tests

```sh
PYTHONPATH=tools python3 -m pytest -q tools/rsi/tests
scripts/check python
```

The tests need no network and no credentials. They cover signature
normalization, dedupe, the score formula and its cap, ordered routing and the
fallback, the append-only store, both adapters against canned CLI output, and
the whole loop on a small fixture set.
