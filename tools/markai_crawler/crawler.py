# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
"""One crawl over the configured repositories."""

import functools
import hashlib
import json
import logging
import resource
import time
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime

from markai_crawler import openrouter, publish, report
from markai_crawler.budget import Budget, LimitReached
from markai_crawler.gitrepo import GitRepo, directory_bytes
from markai_crawler.instructions import plan, resolve
from markai_crawler.runner import RunnerError, RunnerUnavailable, Task
from markai_crawler.scan import scan_repository
from markai_crawler.state import (
    RepositoryState,
    check_free_space,
    prune_caches,
    prune_reports,
    run_lock,
    slug,
)
from markai_crawler.validate import Rejected, apply_edits, check_totals, url_hosts

MAX_ATTEMPTS = 3
log = logging.getLogger("markai_crawler")


def github_url(repository):
    return f"https://github.com/{repository}.git"


def suggestion(repository):
    """Lines that would give a repository without instructions its first one."""
    return "\n".join(
        [
            '@ai:def /update_docs locked="true"',
            "@ai:end",
            f'@ai: /update_docs paths="{", ".join(repository.doc_globs)}" '
            'purpose="Keep these documents accurate and complete for the code in this repository."',
        ]
    )


@dataclass(frozen=True)
class Services:
    """The replaceable parts of a crawl. Credentials live only inside them."""

    github: object
    git_env: dict
    store: object
    # Not needed for a dry run.
    runner: object = None
    url: object = github_url
    git_config: tuple = ()
    clock: object = time.monotonic
    # Exact credential values to remove from reports.
    hidden: object = frozenset()


def crawl(config, services, state_dir, repositories):
    """Crawl repositories one after another and write the report of the run.

    Raises Locked when another run uses the same state directory.
    """
    with run_lock(state_dir):
        started = datetime.now(UTC)
        run_id = started.strftime("%Y%m%dT%H%M%S.%fZ")
        log.info("run started", extra={"run": run_id, "mode": config.mode})
        check_free_space(state_dir, config.storage.min_free_bytes)
        prune_caches(state_dir, [r.name for r in config.repositories])
        budget = Budget(config.run_limits, "run", clock=services.clock)
        results, disk = [], 0
        for repository in repositories:
            results.append(crawl_repository(repository, config, services, state_dir, budget))
            disk = max(disk, directory_bytes(state_dir))
        data = report.write(
            state_dir,
            {
                "run": run_id,
                "mode": config.mode,
                "started": started.isoformat(timespec="seconds"),
                "usage": budget.usage(),
                "peak_memory_bytes": {
                    "crawler": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024,
                    "largest_child": resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss * 1024,
                },
                "peak_state_bytes": disk,
                "repositories": results,
            },
            services.hidden,
        )
        prune_reports(state_dir, config.storage.keep_reports)
        log.info(
            "run finished",
            extra={
                "run": run_id,
                "usage": data["usage"],
                "statuses": {r["repository"]: r["status"] for r in results},
            },
        )
        return data


def crawl_repository(repository, config, services, state_dir, run_budget=None):
    """Crawl one repository and return its result. Never raises for its failures.

    config supplies the mode and the scan, edit, storage and agent settings. Its
    repository list and state_dir are not used. The caller holds the run lock.
    """
    budget = Budget(repository.limits, "repository", run_budget, services.clock)
    result = {
        "repository": repository.name,
        "branch": repository.branch,
        "status": "failed",
        "detail": "",
    }
    try:
        _process(repository, config, services, state_dir, budget, result)
    except LimitReached as error:
        result.update(status="limit", detail=str(error))
    except publish.HumanCommits as error:
        result.update(status="held", detail=str(error))
    except Exception as error:
        result.update(status="failed", detail=f"{type(error).__name__}: {error}")
    result["usage"] = budget.usage()
    level = logging.ERROR if result["status"] == "failed" else logging.INFO
    log.log(
        level,
        "repository finished",
        extra={
            "repository": repository.name,
            "status": result["status"],
            "detail": result["detail"],
            "usage": result["usage"],
        },
    )
    return result


def _process(repository, config, services, state_dir, budget, result):
    budget.check_time()
    actual = services.github.default_branch(repository.name)
    if actual != repository.branch:
        raise RuntimeError(f"configured branch is not the default branch, which is {actual}")
    repo = GitRepo(
        state_dir / "cache" / f"{slug(repository.name)}.git",
        services.url(repository.name),
        services.git_env,
        budget.seconds_left,
        services.git_config,
    )
    commit = repo.fetch(repository.branch, config.storage.cache_bytes)
    scan = scan_repository(repo, commit, config.scan)
    resolution = resolve(scan.files, commit, repository, config.scan)
    result.update(
        commit=commit,
        files_read=[{"path": p, "bytes": len(t.encode())} for p, t in sorted(scan.files.items())],
        files_skipped=[asdict(s) for s in scan.skipped],
        problems=resolution.problems,
        outside_instruction_globs=resolution.outside,
        instructions=[_describe(i, repository, scan) for i in resolution.instructions],
    )
    if not any(i["action"] == "run" for i in result["instructions"]):
        result.update(
            status="no-active-instructions",
            detail="No instruction on the default branch is allowed to run.",
            suggestion=suggestion(repository),
        )
        return

    state = RepositoryState(services.store, repository.name)
    settings = _settings_key(repository, config)
    key = f"{scan.tree}:{settings}"
    if key in state.processed:
        result.update(status="unchanged", detail="Repository and instructions are unchanged.")
        return
    if state.failures.get(key, 0) >= MAX_ATTEMPTS:
        result.update(
            status="held",
            detail=f"Failed {MAX_ATTEMPTS} times on this content. "
            "It will be tried again after a change.",
        )
        return
    if not config.writes:
        result.update(status="planned", detail="Dry run. Nothing was sent, edited or pushed.")
        return

    pull = publish.find_open(services.github, repository, config.branch_prefix, state)
    try:
        _write(repository, config, services, budget, result, repo, scan, state, key, settings, pull)
    except (LimitReached, publish.HumanCommits):
        raise
    except Exception:
        state.fail(key)
        raise


def _write(repository, config, services, budget, result, repo, scan, state, key, settings, pull):
    hosts = set(repository.allowed_link_hosts)
    for text in scan.files.values():
        hosts |= url_hosts(text)
    final, permits, outcomes, stopped = _passes(
        repository, config, services.runner, budget, scan, hosts
    )
    result["outcomes"] = outcomes
    done = [o for o in outcomes if o["result"] == "edited"]
    errors = [o for o in outcomes if o["result"] in ("rejected", "failed")]
    keys = [key]
    if final:
        check_totals(scan.files, final, config.edits)
        body = publish.describe(done, scan.commit, final, not (errors or stopped))
        url, commit = publish.publish(
            repo,
            services.github,
            repository,
            config.branch_prefix,
            state,
            scan,
            final,
            permits,
            config.edits,
            hosts,
            body,
            pull,
        )
        # Merging our own pull request must not look like a new change.
        keys.append(f"{repo.tree_of(commit)}:{settings}")
        result.update(status="published", pull_request=url, changed_files=sorted(final))
    elif pull:
        result.update(
            status="no-changes",
            detail="No edits are needed now, but "
            f"#{pull.number} is still open. Review or close it.",
        )
    else:
        result.update(status="no-changes", detail="The documentation needs no edits.")

    if errors:
        state.fail(key)
        result["detail"] = f"{len(errors)} instruction(s) failed. " + result["detail"]
        if not final:
            result["status"] = "failed"
    elif stopped and stopped.scope == "run":
        # The run's budget or the AI service is used up, so try again next time.
        result["detail"] = str(stopped)
    else:
        state.finish(*keys)
        if stopped:
            result["detail"] = str(stopped)
    if stopped and not final:
        result["status"] = "limit" if isinstance(stopped, LimitReached) else "failed"


def _passes(repository, config, runner, budget, scan, hosts):
    """Run instructions until no new or changed ones remain, or a limit is hit."""
    files, edited, ran = dict(scan.files), {}, set()
    permits, outcomes, stopped = [], [], None

    def pending():
        found = resolve(files, scan.commit, repository, config.scan, edited).instructions
        calls = (plan(i, repository)[0] for i in found)
        return [c for c in calls if c and c.instruction.key not in ran]

    number = 0
    try:
        while queue := pending():
            budget.start_pass()
            number += 1
            for call in queue:
                # An earlier edit in this pass may have changed or removed it.
                if call.instruction.key not in {c.instruction.key for c in pending()}:
                    continue
                outcome = {
                    "location": call.instruction.location,
                    "pass": number,
                    "purpose": call.purpose,
                    "summary": "",
                    "files": [],
                }
                allows = functools.partial(call.allows, repository=repository)
                try:
                    proposal = runner.propose(
                        Task(
                            repository.name,
                            call.purpose,
                            call.paths,
                            {p: t for p, t in files.items() if allows(p) is None},
                            dict(files),
                        ),
                        budget,
                    )
                    ran.add(call.instruction.key)
                    changed = apply_edits(proposal, files, allows, scan, config.edits, hosts)
                except RunnerError as error:
                    ran.add(call.instruction.key)
                    outcome.update(result="failed", detail=str(error))
                except Rejected as error:
                    outcome.update(result="rejected", detail=str(error))
                else:
                    files.update(changed)
                    edited.update(dict.fromkeys(changed, number))
                    if changed:
                        permits.append(allows)
                    outcome.update(
                        result="edited" if changed else "no-changes",
                        summary=proposal.summary[:1000],
                        files=sorted(changed),
                    )
                outcomes.append(outcome)
                log.info(
                    "instruction finished",
                    extra={
                        "repository": repository.name,
                        "location": outcome["location"],
                        "pass": number,
                        "result": outcome["result"],
                        "detail": outcome.get("detail", ""),
                    },
                )
    except (LimitReached, RunnerUnavailable) as error:
        stopped = error
    final = {p: t for p, t in files.items() if scan.files.get(p) != t}
    return final, permits, outcomes, stopped


def _describe(instruction, repository, scan):
    call, reason = plan(instruction, repository)
    entry = {
        "command": instruction.command,
        "attributes": instruction.attributes,
        "path": instruction.path,
        "line": instruction.line,
        "commit": instruction.commit,
        "locked": instruction.locked,
        "included_from": instruction.included_from,
        "action": "run" if call else "report-only",
        "reason": reason or "",
    }
    if call:
        entry["target_files"] = sorted(p for p in scan.files if call.allows(p, repository) is None)
    return entry


def _settings_key(repository, config):
    """Change the key whenever the same content could give another result."""
    agent = replace(config.agent, credential="")
    body = json.dumps(
        [
            asdict(repository),
            asdict(agent),
            asdict(config.scan),
            asdict(config.edits),
            openrouter.SYSTEM,
            openrouter.TOOLS,
        ],
        sort_keys=True,
    )
    return hashlib.sha256(body.encode()).hexdigest()[:16]
