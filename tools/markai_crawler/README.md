# MarkAI crawler

`markai-crawler` goes through a configured list of GitHub repositories every 24
hours. It reads each repository's default branch, finds MarkAI instructions, has an
AI model carry out the allowed ones and opens a pull request. It never merges, and
it does nothing but read and report until `mode = "write"` is set.

It needs Python 3.11 or later, `git` and `gh`. It uses the shared
[parser](../ma/parser.py) and has no other Python dependencies. The
[OpenRouter](https://openrouter.ai/docs) client is a small module on the standard library, so that every paid request
passes the budget check and the service that holds credentials installs no
third-party packages.

## Instructions

`/update_docs` keeps documentation up to date. Put the lines in a tracked `.md`
or `.ma` file on the default branch, outside code blocks:

```text
@ai:def /update_docs locked="true"
@ai:end
@ai: /update_docs paths="README.md, docs/**/*.md" purpose="Keep setup steps and command names correct."
```

| Attribute           | Meaning                                                                                                               |
| ------------------- | --------------------------------------------------------------------------------------------------------------------- |
| `paths`             | Required. Comma-separated paths or globs from the repository root. `*` stays inside one folder, `**` crosses folders. |
| `purpose`           | Required. What to keep up to date, in at most 2,000 characters.                                                       |
| `locked` or `lock`  | With `"true"`, the crawler still runs the instruction but refuses any edit that changes its definition or call.       |
| `preempt` or `prio` | With `"true"`, runs before the others.                                                                                |
| `security` or `sec` | With `"ring0"`, the crawler only reports it, for a person to handle.                                                  |

The rules of the [reference parser](../ma/README.md) apply. A call needs an
earlier definition in the same file, definition values win, and fenced or
indented examples are not instructions. The crawler reports every other command,
`setup` and `cmd` block without running it.

`@ai:include="path.ma"` pulls in a tracked file of the same repository, relative
to the including file. Cycles, missing files and paths that leave the repository
are reported. Depth and count are limited.

When an edit adds or changes an instruction, the crawler runs the new one in the
next pass of the same run. It stops when no new instruction remains or at a limit.
Such an instruction can only do what the configuration allows, and it lands in
the same pull request for review. Only a person can add a locked instruction.

## What can be edited

A file must match both the instruction's `paths` and the repository's `doc_globs`,
and be `.md`, `.markdown`, `.rst`, `.adoc` or `.ma`. These are always refused:

- Hidden paths such as `.github/`, workflow folders, crawler files, `CODEOWNERS`,
  and agent files such as `AGENTS.md`, `CLAUDE.md` and `SKILL.md`
- Paths that leave the repository or pass through a symlink or submodule
- Changes to locked instructions, deletions, and changes above the size limits
- Text that looks like a credential, or links to a host the repository does not use yet

One refused edit discards that instruction's whole answer.

## Security model

- Instructions come only from the default branch of listed repositories. Issues,
  pull requests and other branches are never read as instructions.
- The model gets the purpose, the target files and a list of file names. It can
  ask for other scanned files of the same repository. It has no credentials,
  shell or network access. Prompts label all repository text as untrusted, and the
  checks above hold even if the model is misled.
- Git objects are read from a bare cache. Nothing is checked out, so repository
  code, hooks, filters and plugins cannot run.
- Files with secret-like names or contents are never sent to the model.
- Repository text goes to OpenRouter and to the company that hosts the model. Every
  request excludes hosts that collect data, and by default also hosts without zero
  data retention (`zdr = true`). Every request turns off the web search plugin. If no
  host qualifies, the repository fails. The crawler never retries with weaker settings.

## Configuration

Start from [deploy/markai-crawler.toml](deploy/markai-crawler.toml). Unknown
settings are errors. `limits.run` covers a whole run and `limits.repository` each
repository. Tokens count input and output, including reasoning. Before each request
the crawler reserves the highest cost it could have, using its size and the prices in
`agent.pricing`. It then records the usage and cost that OpenRouter reports. A request
with an unknown outcome stays charged in full. Hosts above the configured prices are
not used.

To change the model, set `agent.model` to another OpenRouter model that supports tools
and reasoning, and update the prices. If the model's output is malformed, the crawler
asks again at most twice. Rate limits and outages are retried at most twice. A spent
key, a rejected key or a missing host stops the repository until the next run.

A repository is skipped without AI use while its files and settings match the last
completed run or that run's own pull request. After three failures on the same
content it waits for a change. If anyone else pushes to the pull request's branch,
the crawler leaves it alone until it is merged or closed.

## Run by hand

```sh
sed 's/^auth = "credential"/auth = "gh"/' tools/markai_crawler/deploy/markai-crawler.toml > /tmp/crawl.toml
markai-crawler check-config --config /tmp/crawl.toml
markai-crawler run --dry-run --config /tmp/crawl.toml --state-dir "$HOME/.local/state/markai-crawler"
```

This uses your `gh` login and prints the path of the Markdown report. A JSON report
is next to it. Add `--repository owner/name` to limit the run. Exit codes are 0 for
success, 1 for a failed repository, 2 for a configuration error and 75 when another
run is active. Logs are JSON lines on stderr.

## GitHub permissions

Create a fine-grained token, owned by a machine account and limited to the listed
repositories:

| Mode      | Repository permissions                                                  |
| --------- | ----------------------------------------------------------------------- |
| `dry-run` | Contents: read, Metadata: read                                          |
| `write`   | Contents: read and write, Pull requests: read and write, Metadata: read |

Do not grant Workflows, Administration or any organization permission. Contents
write also lets a token push to an unprotected default branch. The crawler refuses
to, but a ruleset that requires pull requests on `main` enforces it on GitHub.

## Install on a server

The service expects systemd 254 or later. Run as root, with `COMMIT` set to a
reviewed commit on `main`.

```sh
apt install git gh python3-venv
COMMIT=<full commit id>
RELEASE=/opt/markai-crawler/releases/$COMMIT
python3 -m venv "$RELEASE"
"$RELEASE/bin/pip" install --no-deps "git+https://github.com/epsilon-records/markai@$COMMIT"
ln -sfn "$RELEASE" /opt/markai-crawler/current

DEPLOY=$(echo "$RELEASE"/lib/python3*/site-packages/markai_crawler/deploy)
install -Dm644 "$DEPLOY/markai-crawler.sysusers" /etc/sysusers.d/markai-crawler.conf
systemd-sysusers
install -Dm644 "$DEPLOY/markai-crawler.toml" /etc/markai-crawler/config.toml
install -m644 "$DEPLOY/markai-crawler.service" "$DEPLOY/markai-crawler.timer" /etc/systemd/system/

install -dm700 /etc/credstore.encrypted
systemd-ask-password -n "GitHub token:" | systemd-creds encrypt \
  --name=markai-crawler.github-token - /etc/credstore.encrypted/markai-crawler.github-token

systemd-analyze verify /etc/systemd/system/markai-crawler.{service,timer}
systemctl daemon-reload
systemctl start markai-crawler.service
journalctl -u markai-crawler.service -o cat
cat "$(ls -d /var/lib/markai-crawler/reports/* | tail -1)/report.md"
systemctl enable --now markai-crawler.timer
```

`IPAddressAllow` lets the service reach the systemd-resolved stub. If
`/etc/resolv.conf` names another local or private resolver, add its address there.

### Allow writes

Review a dry-run report first. A dry run needs no OpenRouter key.

1. In OpenRouter, create a workspace for the crawler. In its settings, leave input and
   output logging and "OpenRouter Use of Inputs/Outputs" off, and do not enable plugins.
2. In the [privacy settings](https://openrouter.ai/settings/privacy), choose "ZDR only".
   Otherwise a request for zero data retention can also use hosts that keep prompts to
   prevent abuse.
3. [Create a key](https://openrouter.ai/settings/keys) only for the crawler, with a
   credit limit that resets monthly. Daily runs at the default limits cost at most $31
   a month. Do not reuse a key from another tool.
4. Store the key as a systemd credential:

   ```sh
   systemd-ask-password -n "OpenRouter key:" | systemd-creds encrypt \
     --name=markai-crawler.openrouter-api-key - \
     /etc/credstore.encrypted/markai-crawler.openrouter-api-key
   ```

5. Replace the GitHub token with one that has the `write` permissions and set
   `mode = "write"`.

| Task         | Commands                                                                                                                                                                                                                                                                            |
| ------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Upgrade      | Repeat the `COMMIT` to `ln` lines with the new commit. Compare the new `deploy` files with the installed ones, copy the changes and run `systemctl daemon-reload`. Start the service once and read the report.                                                                      |
| Roll back    | `ln -sfn /opt/markai-crawler/releases/<old commit> /opt/markai-crawler/current`, then restore the matching unit files and run `systemctl daemon-reload`. State files stay compatible.                                                                                               |
| Stop writing | Set `mode = "dry-run"`.                                                                                                                                                                                                                                                             |
| Disable      | `systemctl disable --now markai-crawler.timer` and `systemctl stop markai-crawler.service`                                                                                                                                                                                          |
| Uninstall    | Disable it. Remove both units, `/etc/sysusers.d/markai-crawler.conf`, `/etc/markai-crawler`, `/etc/credstore.encrypted/markai-crawler.*`, `/opt/markai-crawler` and `/var/lib/markai-crawler`. Run `systemctl daemon-reload` and `userdel markai-crawler`. Revoke both credentials. |

Reports and state live in `/var/lib/markai-crawler`, readable only by the service
user. systemd limits CPU, memory and single file size. The crawler itself limits
each cache, keeps the latest reports and refuses to start when the disk is nearly
full.

## Tests

From the repository root, after the setup in [tools/ma/README.md](../ma/README.md):

```sh
.venv/bin/python -m pytest -q tools/markai_crawler/tests
```

The tests use local Git repositories, a fake GitHub, a fake runner and a local fake
OpenRouter server. They need no internet access or credentials.

To crawl from other code, call `crawl_repository` in [crawler.py](crawler.py). It takes
the configuration, limits and state directory as arguments, and a `Services` object with
the GitHub client, AI runner and state store. The command line and the timer only call
it. Run one crawl per process, because it collects the parser's warnings through the
root logger.
