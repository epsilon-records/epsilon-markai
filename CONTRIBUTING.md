# Contributing

## Checks

One command runs every formatter, linter and static analyser. CI runs the same one on
pull requests.

```sh
scripts/check               # everything
scripts/check web python    # some groups: web python shell workflows systemd
scripts/check --fix         # apply the formatters first
```

You need Node.js 22.22 or later and [uv](https://docs.astral.sh/uv/). The script fetches
everything else. It checks the systemd units with your own `systemd-analyze`, and skips
them if you have none.

| Files                           | Tools              | Settings                         |
| ------------------------------- | ------------------ | -------------------------------- |
| Python                          | Ruff               | `ruff.toml`                      |
| HTML, CSS, JavaScript, JSON, MD | Prettier           | defaults, `.prettierignore`      |
| JavaScript                      | ESLint             | `scripts/eslint.config.mjs`      |
| CSS                             | Stylelint          | `scripts/stylelint.config.json`  |
| Shell                           | ShellCheck         | defaults                         |
| Workflows                       | actionlint, zizmor | defaults, zizmor's strictest set |
| systemd units                   | systemd-analyze    | defaults                         |

Versions are pinned in `scripts/pyproject.toml` and `scripts/package.json`, each with a
lockfile. Raise one in its own pull request.

Fix a finding rather than silence it. If a rule is wrong for one line, disable it on that
line and say why beside it. `.prettierignore` gives a reason for every file it leaves out.

After you change a template in `tools/site/`, run `python3 tools/site_pages.py` too. It
writes the pages in `website/`.

## Tests

The commands are in [tools/ma/README.md](tools/ma/README.md#python-api-and-testing).

## Blame

Commits that only change formatting are listed in `.git-blame-ignore-revs`. GitHub skips
them in blame. To do the same locally:

```sh
git config blame.ignoreRevsFile .git-blame-ignore-revs
```
