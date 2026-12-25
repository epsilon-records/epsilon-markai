# Budget-aware model router

`python -m model_router` selects a model and an effort for one Orca task,
enforces a per-task and a per-run USD cap, and degrades to a cheaper model
rather than failing the task on budget. It records every decision and every
owner metrics report in an append-only JSONL store. It never launches a worker
and never merges. See [DESIGN.md](DESIGN.md) for the policy, the fallback and
the audit trail.

## Commands

```sh
PYTHONPATH=tools python3 -m model_router decide   # select and enforce, one task
PYTHONPATH=tools python3 -m model_router report   # cost/quality per run and task
PYTHONPATH=tools python3 -m model_router demo     # under budget, then nearly exhausted
```

Every command takes `--json`. `--config PATH` selects another configuration
(default [config/router.toml](config/router.toml)) and `--store PATH` overrides
the store.

`decide` accepts `--task-type`, `--units` (estimated million tokens),
`--min-quality`, `--max-latency`, `--per-task-cap`, `--per-run-cap`, `--run-id`
and `--task-id`. `--ledger stub|synthetic|env` picks the budget source; the
default `stub` blocks nothing. For `synthetic`, `--balance`, `--run-usage`,
`--task-usage` and repeatable `--quota-exhausted` describe the ledger.

```sh
# The launch options a decision emits go straight to Orca:
orca orchestration worker-start --agent <agent> --model <model> --effort <effort>
```

`report` appends the summary it prints, so the report is auditable.

## Configuration

The config is TOML, validated strictly; an unknown key is an error. It lists the
candidate models, their classes, the policy weights, the caps, the launch
options and the quota sources. No secret belongs in it: a quota source names the
environment variable or secret that carries a key or a published balance, and
the value is never read.

## Tests

```sh
PYTHONPATH=tools python3 -m pytest -q tools/model_router/tests
scripts/check python
```

The tests need no network and no credentials. They cover the policy score and
its filters, cap enforcement, the fallback ladder and deferral, all three
ledgers, the metrics summary, the CLI, and the whole loop on a synthetic ledger.
