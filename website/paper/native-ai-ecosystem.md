# MarkAI in the native-AI ecosystem

_How Epsilon writes instructions its agents can carry out_

**Published:** markai.tools/paper · **Status:** draft for review · **Date:** 25 December 2026

---

## Abstract

MarkAI is an instruction layer for Markdown. A line beginning `@ai:` is an
instruction; the rest of the document is still a document. We built the parser,
a command-line tool and a VS Code extension in the [markai
repository](https://github.com/epsilon-records/markai), and then used the format
and the repository as the hitching post for the agent tooling behind our own
products. This paper describes what MarkAI is, the native-AI ecosystem it sits
inside — EpsilonKit, Epsilon Code, Epsilon CEO, the budget-aware model router
and EpsilonKit ID — and how we actually use it: a crawler that carries out
instructions in our repositories, an RSI self-improvement inbox, Pi bot tools, a
self-starting adversarial code reviewer, and a classical, explainable model
auto-router. We also say plainly what is finished, what is still rough, and what
we have deliberately left as a design proposal rather than shipped code.

## 1. What MarkAI is

MarkAI is a strict extension of Markdown. Instructions use the `@ai:` prefix, and
a slash command must be defined before it is called:

```text
@ai:def /update_docs locked="true"
@ai:end
@ai: /update_docs paths="README.md, docs/**/*.md" purpose="Keep setup steps correct."
```

A reader who ignores `@ai:` sees ordinary prose. A MarkAI-aware tool sees a
structured instruction with a command and a dictionary of attributes. The
[reference implementation](https://github.com/epsilon-records/markai/tree/main/tools/ma)
is a small Python package with three faces:

- **A parser.** `ma.parser.parse_document` returns `(instructions, remaining)`:
  the extracted instructions in source order and the Markdown that is left once
  the recognized directive lines are removed. Parsing itself never executes
  anything and never writes a file.
- **A CLI.** `ma process FILE` and `python -m ma.markai_cli` expose the same
  parser from a terminal, including an interactive prompt.
- **A Python-Markdown extension.** `MarkAIExtension` removes instructions during
  rendering and stores equivalent `InstructionNode` objects on the Markdown
  instance so a host application can act on them.

There is also an independent
[VS Code extension](https://github.com/epsilon-records/markai/tree/main/vscode-extension)
that contributes a single palette command, `MarkAI: Checkpoint`.

The format is defined in two historical specifications,
[MARKAI_V1.0.md](https://github.com/epsilon-records/markai/blob/main/MARKAI_V1.0.md)
and [MARKAI_V1.1.md](https://github.com/epsilon-records/markai/blob/main/MARKAI_V1.1.md),
but the code is the contract. [SPEC.md](https://github.com/epsilon-records/markai/blob/main/SPEC.md)
draws the line precisely: the implemented subset includes slash syntax,
definition precedence, priority ordering, annotation filtering and protection of
fenced examples. The v1.1 specification's remote API execution, authentication,
response processing and network middleware are **not** implemented. Neither are
automatic scheduling, interval checks, lock or security enforcement, an audit
store or recursive loading. Those sections are design history, not features, and
we would need separate designs and external services before we could claim them.

What the executor does ship is deliberately small. Instructions that are marked
with `prio` or `preempt` run first; plugins can hook pre-processing,
per-instruction execution and post-processing; and exactly one built-in command
writes state — `/sync` writes `.markai/LAST_SYNC.txt` in the working directory.
Plugins run with the host's privileges, and the parser logs attribute values, so
we keep secrets out of documents.

## 2. The ecosystem around it

MarkAI the format is one thing; the MarkAI repository is also where we keep the
glue between our agents. The wider native-AI ecosystem currently looks like
this.

- **[EpsilonKit](https://github.com/epsilon-records/epsilonkit)** is our desktop
  workspace for building software with AI agents: a chat, a Git workspace, a
  terminal, worktrees, and bots and automations. It was forked from
  [Orca](https://github.com/stablyai/orca), and it runs a long list of agent
  CLIs, including **Pi**, with structured chat and background helpers shown as
  rows. The Pi tools described below are written for exactly this harness.
- **Epsilon Code** is our developer CLI and TUI. It and Epsilon CEO live in the
  [Epsilon monorepo](https://github.com/epsilon-records/epsilon).
- **Epsilon CEO** is the control plane — the same monorepo, with the product
  site in
  [epsilon-ceo](https://github.com/epsilon-records/epsilon-ceo) and described
  there as "powered by EpsilonKit".
- **The budget-aware model router** is
  [`tools/model_router`](https://github.com/epsilon-records/markai/tree/natehouk/model-router-classical/tools/model_router)
  in the markai repository, built under item 890. It is a classical policy, not
  a learned one: it scores candidate models, enforces per-task and per-run USD
  caps, and degrades instead of failing.
- **[EpsilonKit ID](https://github.com/epsilon-records/epsilonkit-id)** is the
  account portal for `epsilonkit.id`, built with React, Vite and Clerk.

MarkAI's role in that picture is twofold. It is the readable instruction
language we want humans to write and agents to read, and the markai repository is
a shared, config-driven home for tooling that does not belong inside any single
product.

## 3. How Epsilon actually uses it

### 3.1 The crawler carries out instructions in our repositories

[`tools/markai_crawler`](https://github.com/epsilon-records/markai/tree/main/tools/markai_crawler)
is a daily service. It walks a configured list of GitHub repositories, reads the
default branch with the shared parser, carries out the instructions it is allowed
to carry out with an AI model, and proposes the result as a pull request. It never
merges. Until `mode = "write"` is set it does nothing but read and report.

The first instruction is a single locked command, and the markai repository
defines it in
[MARKAI.md](https://github.com/epsilon-records/markai/blob/main/MARKAI.md):

```text
@ai:def /update_docs locked="true"
@ai:end
@ai: /update_docs paths="README.md, tools/ma/README.md, vscode-extension/README.md, docs/**/*.md" purpose="Keep these documents accurate and complete for the code in this repository."
```

The crawler's own instruction is deliberately kept outside its edit set, so it
can never rewrite its own mandate. The security model is unusually strict for a
bot with write access: instructions come only from the default branch; the model
has no credentials, shell or network access; repository text is labelled
untrusted; git objects are read from a bare cache so application code cannot run;
files with secret-like names or contents are never sent; and every request
excludes providers that collect data and, by default, providers without zero
data retention. Locked instructions cannot be edited, and every other command,
`setup` and `cmd` block is reported but not run.

The crawler is configured for two repositories today — `epsilon-records/markai`
and `epsilon-records/epsilon-knowledge` — and the shipped configuration stays in
`dry-run` mode.

### 3.2 The RSI self-improvement inbox

[`tools/rsi`](https://github.com/epsilon-records/markai/tree/main/tools/rsi) is
the first slice of a recursive-self-improvement inbox, merged in
[PR #17](https://github.com/epsilon-records/markai/pull/17). It reads real
failures from GitHub Actions and from Orca, collapses them into one entry per
recurring signature, scores each entry in the open, routes it to a target and an
action, and drafts a proposal with evidence, blast radius and rollback. It never
opens a pull request and never merges.

Its scoring is deliberately not a black box:

```text
score = frequency × severity × tractability
```

Every input — the occurrence count, the frequency cap, the severity and
tractability tables, the category, the formula — is stored beside the score.
Remediation is delegated behind an interface to item 736 and approval to item
897, and both are stubbed until those items publish an API. The committed store
is a real run. The recurring failure it chose was a lint rule in
`epsilon-records/epsilonkit`, and the demo explicitly skips the account-billing
block because that failure is not code-fixable.

### 3.3 Pi bot tools

[`tools/pi-bot-tools`](https://github.com/epsilon-records/markai/tree/main/tools/pi-bot-tools)
is a set of three extensions for the Pi coding agent, merged in
[PR #19](https://github.com/epsilon-records/markai/pull/19). They are
for bots on a non-Claude model:

- `background` starts a long shell command and wakes the idle bot with the
  result when it ends. It caps concurrency at eight jobs, stops each after twelve
  hours, keeps bounded output in a private temporary folder, and cleans up when
  the chat ends.
- `web_search` returns titles, URLs and snippets from Exa's hosted server.
- `web_read` reads one public web page as text, resolving and re-checking every
  address, refusing loopback and private addresses, and following at most five
  redirects.

None of them needs a key, an account or an npm package. The web tools come with
an honest warning in their README: Exa sees every query and may use its terms to
improve its service, and page text is not to be trusted — it is wrapped and
labelled as information, but no wrapper can rule out a misled bot.

### 3.4 A self-starting adversarial code reviewer

[`tools/adversarial_review`](https://github.com/epsilon-records/markai/tree/main/tools/adversarial_review),
merged in
[PR #21](https://github.com/epsilon-records/markai/pull/21), is a fresh Claude
Code session that did not write a change and tries to break it. A second fresh
session then tries to disprove each finding, and only what survives is reported.
`auto_review.py` can review waiting pull requests in private repositories one per
run and post one comment for each. It never approves, blocks, labels or merges,
and nothing in the repository starts it by itself.

The reviewer is a hermit: it gets a temporary copy of the files and the diff,
with no history, remote or symbolic link, and only `Read`, `Grep` and `Glob`
tools confined to that copy. It caps itself at three million tokens per review and
thirty minutes per session, and it refuses to start under memory pressure. The
README is candid that this is a folder limit enforced by Claude Code, not an
operating-system sandbox, and that an empty review is not proof of safety.

### 3.5 A classical, explainable model auto-router

[`tools/model_router`](https://github.com/epsilon-records/markai/tree/natehouk/model-router-classical/tools/model_router),
built under item 890 and open in
[PR #23](https://github.com/epsilon-records/markai/pull/23), selects a model and
an effort for one Orca task and enforces a per-task and per-run USD cap. It never
launches a worker and never merges; a decision carries the launch options that
`orca orchestration worker-start --agent --model --effort` takes.

The policy is written down and stored, not learned:

```text
score = quality_weight × quality_norm
      + latency_weight × latency_norm
      − cost_weight × cost_norm
      + task_type_bonus
```

Candidates are filtered by required quality class, accepted latency class,
provider quota state and then the budget. Filters only remove candidates; the
score orders what remains. Ties break by lower estimated cost, then by model
name, so the same input always yields the same decision. The full candidate
table, with each score component and every exclusion reason, is stored beside
the decision. The budget ledger is a narrow interface — `get_balance`,
`get_usage`, `check_cap`, `get_quota` — backed by item 741 and item 742, and it
ships as a stub until those publish an API. No secret is read into a record.

## 4. Two end-to-end examples

### 4.1 An instruction in a repository

The instruction in section 3.1 is live in `epsilon-records/markai`. When the
crawler reads that repository, the parser returns exactly one instruction:
`/update_docs`, with `locked="true"`. The crawler checks it against the
repository's `doc_globs` and the instruction's `paths`, plans edits to the three
READMEs the instruction names, and — in `write` mode — would push one crawler
branch and open one pull request for review. Because `/update_docs` is locked,
the crawler refuses any edit that changes its own definition or call.

We verified the plan against the commit that introduced the instruction
([PR #13](https://github.com/epsilon-records/markai/pull/13)): a local dry run
planned one instruction with action `run` at `MARKAI.md:8`, targeting
`README.md`, `tools/ma/README.md` and `vscode-extension/README.md`, and
`MARKAI.md` was not a target. A second repository, `epsilon-records/epsilon-knowledge`,
has the same locked instruction in its own `MARKAI.md`
([PR #311](https://github.com/epsilon-records/epsilon-knowledge/pull/311)).
Because the shipped configuration is still `dry-run`, **no crawler-opened pull
request has landed yet**; that is the honest state of this example.

A concrete, agent-authored change in the same repository is the RSI slice. The
commit that added `tools/rsi`
(`da63140`, "Add the first slice of the RSI self-improvement inbox", authored by
`rsi-worker`) became [PR #17](https://github.com/epsilon-records/markai/pull/17)
and was merged. The agent both wrote the tooling and produced the committed
audit store that the tool ships with.

### 4.2 The router's fallback decision

Running `python -m model_router demo` holds one task constant — a small code
change, 0.5 million tokens, standard quality, $2.00 per-task cap and $8.00
per-run cap — and changes only the ledger. The committed run in
`tools/model_router/data/decisions.jsonl` records both outcomes:

- **Under budget.** A healthy balance of $25.00 and an available OpenRouter
  quota select `codex-sol` at medium effort for an estimated $2.00. It is the
  best policy score within budget, the launch options are
  `{agent: codex, model: gpt-6.2-sol, effort: medium}`, and the reason is stored
  in the record.
- **Nearly exhausted.** The balance is $0.45, the run has spent $7.50, and the
  OpenRouter quota is exhausted. The router tries and records every step:
  `codex-sol` at medium and then low effort, then `claude-sonnet` at medium and
  then low effort, each rejected with `balance $0.4500 below cost`. It finally
  selects `claude-haiku` at low effort for an estimated $0.24, with the reason
  that the preferred model did not fit and the quota was exhausted. The task
  still runs. A task is never failed on budget; if nothing fits at all, the
  router records a `deferred` decision with the caps, the balance and the reason.

This is the whole point of the router in one record: the fallback is a visible,
ordered ladder with a written reason at every rung, not a silent downgrade.

## 5. What works, what is rough, and where we are going

**What works.** The parser is small, tested and honest about its limits; it
extracts instructions without executing them. The crawler's security model is
thought through, and its defaults are read-only. The RSI inbox stores every
score input, so its ranking can be audited. The router is classical and
transparent by construction. The Pi bot tools are dependency-free and tested
against a real Pi in RPC mode, and the adversarial reviewer separates finding
from disproof and can start on its own.

**What is still rough.** The crawler has never run a write mode in production;
its only path from instruction to merged change is still a human reviewing a
pull request. The RSI inbox routes to stubbed adapters: item 736 has no
remediation interface and item 897 has no approval interface, so the inbox can
propose but not fix. The router's ledger is stubbed for the same reason — items
741 and 742 are not published — and its pull request is open, not merged. The
adversarial reviewer depends on a Claude plan and is confined by Claude Code's
folder limit, not by the operating system. `web_search` sends every query to
Exa, which is a real privacy cost, not a footnote. And several MarkAI v1.1
features — remote execution, authentication, middleware — are specification
text only.

**The direction.** We are dogfooding our own agent tooling: the tooling in this
repository is meant to be used by the agents in EpsilonKit and Epsilon Code, and
the friction we find is the backlog. Two tracked threads point the way. Item 955,
_Catch EpsilonKit up with the official Orca, then sync weekly_, is about keeping
our harness in step with upstream with a non-AI weekly sync script that opens a
pull request and never merges — trust in automation, with a human in the loop.
Item 890 is the router, and its open pull request is the next slice to land. The rule we are trying to hold to is the one the corpus already
demonstrates: make the instruction readable, make the execution reviewable, and
never let the automation merge itself.

## 6. Links and key files

- Repository: [epsilon-records/markai](https://github.com/epsilon-records/markai)
- Parser, CLI and Markdown extension: [`tools/ma`](https://github.com/epsilon-records/markai/tree/main/tools/ma)
- Implemented behavior: [`SPEC.md`](https://github.com/epsilon-records/markai/blob/main/SPEC.md)
- v1.0 and v1.1 specifications: [`MARKAI_V1.0.md`](https://github.com/epsilon-records/markai/blob/main/MARKAI_V1.0.md), [`MARKAI_V1.1.md`](https://github.com/epsilon-records/markai/blob/main/MARKAI_V1.1.md)
- The crawler's own instruction: [`MARKAI.md`](https://github.com/epsilon-records/markai/blob/main/MARKAI.md)
- Daily crawler: [`tools/markai_crawler`](https://github.com/epsilon-records/markai/tree/main/tools/markai_crawler)
- RSI self-improvement inbox: [`tools/rsi`](https://github.com/epsilon-records/markai/tree/main/tools/rsi)
- Pi bot tools: [`tools/pi-bot-tools`](https://github.com/epsilon-records/markai/tree/main/tools/pi-bot-tools)
- Adversarial code review: [`tools/adversarial_review`](https://github.com/epsilon-records/markai/tree/main/tools/adversarial_review)
- Budget-aware model router: [`tools/model_router`](https://github.com/epsilon-records/markai/tree/natehouk/model-router-classical/tools/model_router) (PR [#23](https://github.com/epsilon-records/markai/pull/23))
- EpsilonKit: [epsilon-records/epsilonkit](https://github.com/epsilon-records/epsilonkit)
- Epsilon Code and Epsilon CEO: [epsilon-records/epsilon](https://github.com/epsilon-records/epsilon)
- EpsilonKit ID: [epsilon-records/epsilonkit-id](https://github.com/epsilon-records/epsilonkit-id)

---

_This paper is a working document. Statuses are as of 25 December 2026; the
repository is the source of truth._
