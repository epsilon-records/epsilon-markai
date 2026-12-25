# Budget-aware model router — design note

## What this is

A small, reversible slice of a budget-aware model router for Orca agents and
workers. It chooses a model and an effort for one task, enforces a per-task and
a per-run USD cap, and degrades to a cheaper model or a clear deferral instead
of failing the task on budget. It records every decision and every owner
metrics report in an append-only JSONL store. It never starts a worker itself
and never merges anything.

The first slice lives in markai because the router is reusable tooling: it is
config-driven and its ledger is an external interface, so it does not belong
inside any one target.

## What this owns, and what it does not

The router owns **model selection and budget enforcement** only.

- **The ledger is items 741 and 742.** Item 741 is the unified USD account
  balance; item 742 is the USD spending dashboard. Neither has published an API
  yet, so `model_router.budget` defines one narrow interface and ships a stub
  plus two test doubles. Swapping in the real client touches no policy code.
- **The seam is four reads and one check.** See [The budget interface](#the-budget-interface).
- **Launching is Orca's.** A decision carries `agent`, `model` and `effort` as
  the launch options for `orca orchestration worker-start --agent --model
--effort`. The router does not launch anything.

## Pipeline

```
request -> evaluate candidates -> enforce caps -> store decision -> report
```

1. **Request.** A `TaskRequest` names the task type, an estimated size in
   million tokens, a required quality class, an accepted latency class, the
   caps and the run and task ids. The whole request is stored beside the
   decision.
2. **Evaluate** (`policy.evaluate_candidates`). Every candidate model in the
   config is scored and filtered. The quota state is read first, so an
   exhausted OpenRouter quota removes those candidates **before** selection
   rather than failing a task after it starts. The full table, with each score
   component and every exclusion reason, is stored. Nothing is a black box.
3. **Enforce** (`policy.enforce_budget`). The preferred model is tried first,
   then the same model at a lower effort, then the next candidate in score
   order, then a cheaper fallback. Each step asks the ledger `check_cap` and
   compares against the balance. The first step that fits is chosen. If nothing
   fits, the decision is a `deferred` record with the reason — never an error.
4. **Store** (`decisions.RouterStore`). The decision is appended to
   `decisions.jsonl`, reusing the atomic append and strict reader that
   `rsi.store` already ships.
5. **Report** (`metrics.summarize`). Owner metrics fold the decision log into a
   cost and quality summary per run and per task. The summary is appended to
   `metrics.jsonl`, so the report is auditable too.

## The policy

The score is written down and stored, not learned:

```
score = quality_weight * quality_norm
      + latency_weight * latency_norm
      - cost_weight * cost_norm
      + task_type_bonus
```

- `quality_norm`, `latency_norm` and `cost_norm` normalize the candidate's
  class rank and estimated cost against the candidate set. The denominators are
  stored in the decision under `policy`.
- `task_type_bonus` is a small per-task-type preference, by provider or model
  name, from `[policy.task_type.<type>]`.
- Candidates are filtered by the required quality class, the accepted latency
  class, the provider quota state, and then the budget. Filters never choose a
  model, they only remove one; the score orders what remains.
- Ties break by lower estimated cost, then by model name, so the same input
  always yields the same decision.

The estimated cost of a step is
`cost_per_unit_usd * estimated_units * effort_multiplier`. A lower effort is
the smallest fallback: it changes neither the model nor the provider.

## Candidate models

Each `[[models]]` entry in [config/router.toml](config/router.toml) describes
provider, Orca agent id, provider model id, cost per unit, latency class,
quality class, default effort and quota source:

- **Claude** — Opus, Sonnet and Haiku through the `claude` agent.
- **Codex** — Astra and Sol through the `codex` agent.
- **Gemini** — Pro and Flash through the `pi` agent.
- **DeepSeek** — Pro and Flash through the `pi` agent.
- **Local** — a locally served model, cost `0.0`, the final fallback.

The launch options are validated at config load: the agent must be in
`[launch].agents`, the effort must be in `[launch].efforts`, and `effort` is
only emitted beside a `model`, which is what `worker-start` requires. Every
agent id, provider model id and effort in the shipped config was checked
against this host's `orca agent models`, so the router cannot hand Orca an
option it does not take.

No secret belongs in the config or in a decision. A quota source names the
environment variable or secret that carries a key or a published balance; the
value is never read into a record, a log or a report.

## The budget interface

`model_router.budget` defines exactly one interface:

```python
get_balance()                            # item 741: unified USD balance
get_usage(run_id, task_id)               # item 742: spend so far
check_cap(run_id, task_id, per_task_cap_usd,
          per_run_cap_usd, estimated_cost_usd)   # does this step fit?
get_quota(source)                        # is the provider quota exhausted?
```

Three implementations ship:

- `StubLedger` (the default) is optimistic and fails nothing, so a missing
  ledger never blocks a task.
- `SyntheticLedger` is the fixture the demo and the tests drive.
- `EnvLedger` reads a published exhaustion flag or balance from the named
  environment variables. It pulls OpenRouter exhaustion from wherever it is
  tracked, so the fallback fires before the provider refuses a task.

## Fallback

On a budget or quota limit the router degrades, in this order:

1. The preferred model at a lower effort.
2. The next candidate in score order.
3. A cheaper fallback model, down to the local, unmetered one.
4. A `deferred` decision with the caps, the balance and the reason.

A task is never failed on budget. Every attempted step is recorded in
`attempts`, allowed or not, with the reason.

## CLI

```sh
PYTHONPATH=tools python3 -m model_router decide  # select and enforce, one task
PYTHONPATH=tools python3 -m model_router report  # cost/quality per run and task
PYTHONPATH=tools python3 -m model_router demo    # under budget, then nearly exhausted
```

Every command takes `--json` for machine-readable output. `decide` writes the
full decision; `report` appends and prints the metrics summary; `demo` runs the
same task twice and prints both decisions plus the summary.

## The demo

`python -m model_router demo` holds the task constant and changes only the
ledger:

- **Under budget.** A healthy balance and an available OpenRouter quota select
  the best policy score: `codex-sol` at medium effort for $2.00.
- **Nearly exhausted.** The run budget is nearly spent and the OpenRouter quota
  is exhausted. The preferred model no longer fits or is filtered out; the same
  task falls back to `claude-haiku` at low effort for $0.24, within budget. The
  task still runs; it never fails.

The demo writes both decisions and the metrics report to the store; the
committed `tools/model_router/data/` holds the run.

One example explanation line, from the second decision's
`selection.reason` in `data/decisions.jsonl`:

> preferred codex-sol did not fit (balance $0.4500 below cost); chose
> claude-haiku at effort low; quota exhausted removed deepseek-pro, gemini-pro,
> deepseek-flash, gemini-flash

The line names the chosen model, the preferred model and why it was rejected,
and every candidate the OpenRouter quota removed. A reader can replay it from
the stored candidate table.

## Audit trail

Everything is append-only JSONL under the configured store
(`tools/model_router/data`):

- `decisions.jsonl` — one full decision: request, scored candidate table,
  every fallback attempt, quota states, budget check and the launch options.
- `metrics.jsonl` — one owner metrics report per `report` run.

No secret is read, written or logged. Quota sources are recorded by name only.

## Reversibility

Nothing here launches a worker or writes to a target. To undo the whole slice,
delete `tools/model_router/`, the `model_router` package entry in
`pyproject.toml`, and `tools/model_router/data/`. The store is plain files, so
a reviewer can diff it.
