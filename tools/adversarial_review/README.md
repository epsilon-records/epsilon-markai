# Adversarial code review

A fresh Claude Code session that did not write a change tries to break it. A second fresh
session then tries to disprove each finding, and only what survives is reported. It runs on
the existing Claude sign-in, writes one local file and posts nothing. A second script can
[start it and post the result](#automatic-reviews).

```sh
python3 tools/adversarial_review/review.py OWNER/NAME 123 --output review.json
python3 tools/adversarial_review/review.py OWNER/NAME COMMIT --base main --output review.json
```

It needs Python 3.12, `git`, a signed-in `gh` and a signed-in `claude`. The JSON file has:

- `findings`: file, line, severity, what goes wrong and how, the evidence, and the check;
- `dropped`: the findings that the second session rejected, with its reason;
- `sessions`: tokens by type for each model, the list price, the duration and refused calls.
  The list price is an equivalent. The Claude plan is not billed by token.

## Limits on the reviewer

Pull request content is untrusted, so the reviewer:

- gets a temporary copy of the files and the diff, with no history, remote or symbolic link.
  Lock files are in the copy but not in the diff;
- has only `Read`, `Grep` and `Glob`, which `claude --restricted` confines to that copy. It
  has no shell, web, MCP servers, hooks, plugins or `CLAUDE.md`. The script stops a session
  that starts with anything more, or with an API key;
- stops at 3 million tokens per review or 30 minutes per session, and does not start while
  load is above 8 or less than 3 GiB of memory is available.

Claude Code enforces the folder limit, not the operating system: the `claude` process itself
can read the home directory, because it needs its sign-in. The live test below checks the
limit and is worth repeating after a Claude Code update. Text in a pull request can still
try to talk the reviewer out of a finding, so an empty review is not proof of safety.

## Why not `/code-review`

Claude Code's own `/code-review` runs headless with these limits, but it is written for a git
checkout and a shell, which this reviewer must not have. Its instructions change with Claude
Code versions, and it gave neither evidence nor a separate check in our trial. One
[short prompt](prompt.md) that we can version fits better.

## Automatic reviews

`auto_review.py` reviews waiting pull requests in private repositories, one per run, and posts
one comment for each. It never approves, blocks, labels or merges. Nothing in this repository
starts it.

```sh
python3 -B tools/adversarial_review/auto_review.py setup    # save the switch-on time
python3 -B tools/adversarial_review/auto_review.py pending  # exit 0 only if a review can start now; uses no AI
python3 -B tools/adversarial_review/auto_review.py run      # review one pull request and comment on it
python3 -B tools/adversarial_review/auto_review.py status   # reviews used, tokens and what is waiting
```

`run --pull OWNER/NAME#NUMBER` reviews that one, even if it was ready before the switch-on.
`run --hold` stops before posting, so that you can read the comment. The next `run` posts it.

Its private folder is `~/.local/state/adversarial-review/`. `ADVERSARIAL_REVIEW_STATE` can name
another one, as an absolute path; an empty or relative value stops the script. Before `setup`,
write `repositories.txt` there with mode 600 and one `owner/name` per line. The folder also holds
the full results and `ledger.jsonl`, which gets a line before each review starts.

- At most 50 reviews start in any 7 days. Failures, crashes, second reviews and tests count.
  If the ledger or the list is missing, damaged or readable by others, nothing runs.
- A pull request waits if it became ready after the last `setup` and is not a draft or from a
  bot. The one that has been ready longest goes first.
- A pull request gets at most two starts: a second one only after a failure, or when the first
  review had a serious finding and there are new commits.
- After three failed reviews in a row nothing starts until `setup` runs again.
- It posts only if the repository is listed and GitHub confirms that it is private, and the
  pull request is still open on the reviewed commit. Otherwise the result stays local.
- Findings are untrusted text. Mentions, references, links, HTML and images are made inert,
  and text that looks like a key or token is masked. Masking works by pattern, so it can miss
  an unusual secret.

Install a commit as a read-only copy and run that copy, so that an edit in a checkout cannot
change what runs.

## Tests

```sh
uv run --no-project --with pytest python -m pytest -q tools/adversarial_review/tests
REVIEW_LIVE=1 uv run --no-project --with pytest python -m pytest -q tools/adversarial_review/tests
```

The second command also asks a real session to read outside its folder, `~/.claude`
included. It uses a little of the Claude plan.
