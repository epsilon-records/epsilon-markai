# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
"""Push validated files to a crawler branch and open or update its pull request.

Nothing here talks to the agent. The final contents are validated again against
the default branch before anything leaves the machine.
"""

from markai_crawler.secretscan import find_secrets
from markai_crawler.validate import Rejected, check_file, check_totals

TRAILER = "Generated-by: markai-crawler"
TITLE = "Update documentation from MarkAI instructions"


class HumanCommits(RuntimeError):
    """The crawler branch has commits the crawler did not create."""


def find_open(github, repository, prefix, state):
    """Return the open crawler pull request, if it is safe to replace its commit."""
    pulls = github.open_pull_requests(repository.name, repository.branch, prefix)
    if not pulls:
        return None
    if len(pulls) > 1:
        raise HumanCommits(
            "several crawler pull requests are open: " + ", ".join(f"#{p.number}" for p in pulls)
        )
    if pulls[0].head not in state.pushed:
        raise HumanCommits(f"pull request #{pulls[0].number} has commits from someone else")
    return pulls[0]


def quote(text):
    """Show text on GitHub without mentions, links, images or HTML taking effect."""
    lines = str(text).replace("`", "'").replace("\r", "\n").split("\n")
    printable = ("".join(c for c in line if c.isprintable()) for line in lines)
    return "```text\n" + "\n".join(printable)[:2000] + "\n```"


def describe(outcomes, base, files, complete):
    """Build the pull request body from this repository's results only."""
    lines = [
        "The MarkAI crawler carried out documentation instructions found on the default "
        f"branch at `{base[:12]}`. An AI model wrote these edits, so check each claim "
        "against the code before merging.",
        "",
    ]
    if not complete:
        lines += [
            "**The run stopped at a limit or error, so some instructions are not covered.**",
            "",
        ]
    lines += ["Instructions carried out:", ""]
    text = "\n".join(
        f"{o['location']} (pass {o['pass']}): {o['purpose']}\n  {o['summary']}" for o in outcomes
    )
    lines += [
        quote("[withheld: looks like a credential]" if find_secrets(text, strict=True) else text),
        "",
        "Files changed:",
        "",
        quote("\n".join(sorted(files))),
        "",
        "The crawler replaces its own commit when the default branch changes. It stops "
        "updating this pull request once anyone else pushes to the branch. It never merges.",
    ]
    return "\n".join(lines) + "\n"


def publish(
    repo,
    github,
    repository,
    prefix,
    state,
    scan,
    files,
    permits,
    edit_limits,
    known_hosts,
    body,
    pull,
):
    """Commit files on top of the scanned commit. Return (pull request URL, commit)."""
    for path, text in files.items():
        if not any(allows(path) is None for allows in permits):
            raise Rejected("a changed file is not covered by any instruction")
        check_file(
            path, scan.files.get(path, ""), text, lambda _: None, scan, edit_limits, known_hosts
        )
    check_totals(scan.files, files, edit_limits)

    commit = repo.commit_files(scan.commit, files, f"docs: {TITLE}\n\n{TRAILER}\n")
    changes = repo.changes(scan.commit, commit)
    if {path for *_, path in changes} != set(files) or any(
        new_mode != "100644" or status not in "AM" for _, new_mode, status, _ in changes
    ):
        raise Rejected("the commit does not match the validated files")

    if pull and repo.tree_of(commit) == _known_tree(repo, pull.head):
        return pull.url, pull.head

    branch = pull.branch if pull else f"{prefix}/docs-{scan.commit[:12]}"
    if not branch.startswith(prefix + "/") or branch == repository.branch:
        raise Rejected("refusing to push outside the crawler's branches")
    head = repo.remote_head(branch)
    if (pull and head != pull.head) or (head and head not in state.pushed):
        raise HumanCommits(f"branch {branch} has commits from someone else")
    # Recorded first, so a crash after the push cannot make our commit look foreign.
    state.pushed.append(commit)
    state.save()
    repo.push(commit, branch, head)

    if pull:
        github.update_pull_request(repository.name, pull.number, body)
        return pull.url, commit
    return github.create_pull_request(
        repository.name, repository.branch, branch, TITLE, body
    ), commit


def _known_tree(repo, commit):
    """Tree of a commit if the cache still has it."""
    result = repo.run("rev-parse", "--verify", "--quiet", f"{commit}^{{tree}}", check=False)
    return result.stdout.decode().strip() if result.returncode == 0 else None
