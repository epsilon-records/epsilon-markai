# RSI self-improvement inbox — design note

## What this is

A small, reversible slice of the "RSI self-improvement inbox": a CLI that reads
real failures, collapses them into recurring signatures, scores each one in the
open, and routes it. It files a proposal and records its handoffs. It never
opens a pull request and never merges.

The first slice lives in markai because the inbox is reusable tooling: it is
config-driven and files improvements against targets such as EpsilonKit and
organization configs, so it does not belong inside any one target.

## What this owns, and what it does not

Following the architecture review, `tools/rsi` owns **ingestion,
normalization, dedupe, scoring and routing**. It owns no remediation and no
approval:

- **Remediation is item 736's.** `rsi.integrations.RemediationAdapter` has one
  method, `submit_finding(finding)`. The pipeline builds a finding (signature,
  target, evidence, score inputs, proposed fix, blast radius, rollback) and
  hands it over. The shipped `StubRemediation` writes the finding to the
  store's outbox and records the expected 736 call
  `submit_finding(finding) -> {finding_id, status, url}`. Swapping in the real
  736 client touches no pipeline code.
- **Approval is item 897's.** `rsi.integrations.ApprovalGate` has one method,
  `request_approval(proposal)`. The shipped `StubApprovalGate` records the
  request; `OrcaItemApprovalGate` is the interim adapter that files one Orca
  item with `orca bot item add` and is explicitly a stand-in for 897, not a
  second inbox. It only runs when `--execute-approval` is passed.

Both interfaces are documented in
[integrations/remediation.py](integrations/remediation.py) and
[integrations/approval.py](integrations/approval.py).

## Pipeline

```
ingest -> normalize -> dedupe -> score -> route -> propose -> handoff (736, 897)
```

1. **Ingest** (`adapters/`). Each adapter emits normalized `Event`s and reads
   only. Two real sources ship:
   - `github_actions`: `gh run list` and `gh api` over the configured
     repositories. One event per failed job, with the failed step, the first
     specific failure annotation, the file paths it names, the run URL and the
     time.
   - `orca_agents`: the configured Orca CLI command (default
     `orca orchestration inbox --json`; set `orca.command` to
     `orca bot work list --json` on a build that exposes it). It captures the
     task, the agent, the message and an error kind (usage limit, task failure,
     stalled, billing).
2. **Normalize + dedupe** (`events.py`). The signature is
   `source;repo;workflow;job;step;normalized-message` for GitHub and
   `source;task;agent;kind;normalized-message` for Orca, hashed to 16 hex
   characters. Normalization removes ANSI codes, timestamps, commit-like
   hashes, `file:line` suffixes and bare numbers, so a new run does not create
   a new signature. A message that diagnoses nothing on its own
   (`Process completed with exit code 1.`, the account-billing block) is
   dropped from the signature and the failed step or job takes its place.
   Evidence links and counts are kept on the entry.
3. **Score** (`score.py`). `score = frequency x severity x tractability`.
   Frequency is the occurrence count capped by `score.frequency_cap`. Severity
   and tractability come from the config by name and category, with documented
   defaults. The full input record (count, cap, severity, tractability,
   category, formula) is stored beside the score, so nothing is a black box.
   The billing category scores `0.0`.
4. **Route** (`route.py`). The first matching rule in `[[routes]]` wins, by
   source, repository, workflow or signature. A rule chooses a target, an
   owner and an action: `propose_pr` (hand to remediation 736, then approval 897) or `orca_item` (file a triage item through 897). An unmatched entry
   falls back to `orca_item` rather than disappearing.
5. **Propose + handoff** (`propose.py`, `pipeline.py`). `rsi demo` picks the
   highest-scoring entry that is actually fixable, builds the finding and the
   human-facing proposal, then calls the two adapters. The proposal carries the
   evidence links, the smallest fix, the blast radius and the rollback. It is
   written before either handoff, so both see the same object.

## Audit trail

Everything is append-only JSONL under the configured store (`tools/rsi/data`):

- `events.jsonl` — every normalized event, with its URL, timestamp and key.
  Re-ingesting the same run appends nothing (`append_events` skips seen keys).
- `ingest-runs.jsonl` — one record per adapter run: time, sources, collected,
  new, duplicates.
- `proposals.jsonl` — one record per demo run: the route, the score and its
  inputs, both handoff receipts, the skipped unfixable entries, and the full
  proposal.
- `outbox/` — the finding and the approval request as readable JSON.

No secrets are read, written or logged. Adapters use the existing `gh` and
`orca` logins and refer to a secret by name only.

## The demo

`python -m rsi demo` runs on the committed store. The recurring failure it
chose is a real one:

> **Enforce changed-code quality — `typescript/consistent-type-assertions`
> ("do not use any type assertions")**, job `code quality`, workflow
> `PR Checks`, repository `epsilon-records/epsilonkit`. Four occurrences on
> 2026-12-23, the last four evidence links in `proposals.jsonl`. Score `10.8 =
4 x 3.0 x 0.9 (lint)`.

The demo deliberately skips the account-billing block (for example the Orca
escalation "GitHub Actions is stopped by billing", and the GitHub annotation
"recent account payments have failed or your spending limit needs to be
increased"). It is not code-fixable, so the scorer gives it tractability `0.0`
and the demo names it under `skipped` instead of proposing a change. The next
real code/CI failure — the type-assertion lint — becomes the demo.

The demo shows the handoffs as stubs because item 736 and item 897 have no
published interface yet. Their expected calls are recorded in the receipts.

## Reversibility

Nothing here merges or writes to a target. To undo the whole slice, delete
`tools/rsi/`, the `rsi` package entry in `pyproject.toml`, and
`tools/rsi/data/`. The store is plain files, so a reviewer can diff it.
