# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
"""Command line entry point."""

import argparse
import logging
import os
import sys
from dataclasses import replace
from pathlib import Path

from markai_crawler import report
from markai_crawler.config import ConfigError, load_config
from markai_crawler.crawler import Services, crawl
from markai_crawler.github import GitHub
from markai_crawler.openrouter import OpenRouterRunner, Transport
from markai_crawler.state import FileStore, Locked

EXIT_FAILED, EXIT_CONFIG, EXIT_LOCKED = 1, 2, 75


def read_credential(name, hidden):
    """Read a credential that systemd placed in the service's private directory."""
    directory = os.environ.get("CREDENTIALS_DIRECTORY")
    if not directory:
        raise ConfigError(f"credential {name}: CREDENTIALS_DIRECTORY is not set")
    try:
        value = (Path(directory) / name).read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        raise ConfigError(f"credential {name} cannot be read") from None
    if not value or any(c.isspace() for c in value):
        raise ConfigError(f"credential {name} is empty or malformed")
    hidden.add(value)
    return value


def child_environment(config, hidden):
    """Build the environment for git and gh from scratch. No AI key goes in."""
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "LANG": "C.UTF-8"}
    if config.github.auth == "gh":
        for name in ("HOME", "XDG_CONFIG_HOME", "GH_CONFIG_DIR"):
            if name in os.environ:
                env[name] = os.environ[name]
    else:
        env.update(
            HOME=str(config.state_dir),
            GH_CONFIG_DIR=str(config.state_dir / "gh"),
            GH_TOKEN=read_credential(config.github.credential, hidden),
        )
    return env


def build(config, hidden):
    """Connect the replaceable parts for a run on this machine."""
    env = child_environment(config, hidden)
    runner = None
    if config.writes:
        runner = OpenRouterRunner(
            config.agent, Transport(read_credential(config.agent.credential, hidden))
        )
    return Services(
        github=GitHub(env),
        git_env=env,
        runner=runner,
        store=FileStore(config.state_dir / "state"),
        hidden=hidden,
    )


def set_up_logging(hidden):
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(report.JsonFormatter(hidden))
    logger = logging.getLogger("markai_crawler")
    logger.handlers = [handler]
    logger.setLevel(logging.INFO)
    logger.propagate = False
    # Keeps ma.parser's logging calls from installing a plain-text handler.
    logging.getLogger().addHandler(logging.NullHandler())


def main(argv=None):
    parser = argparse.ArgumentParser(prog="markai-crawler", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name, text in (
        ("run", "crawl every configured repository once"),
        ("check-config", "validate the configuration and exit"),
    ):
        command = commands.add_parser(name, help=text)
        command.add_argument("--config", type=Path, required=True)
        if name == "run":
            command.add_argument(
                "--dry-run",
                action="store_true",
                help="never write, even if the configuration allows it",
            )
            command.add_argument(
                "--repository",
                action="append",
                default=[],
                metavar="OWNER/NAME",
                help="limit the run to this configured repository",
            )
            command.add_argument("--state-dir", type=Path, help="override state_dir")
    args = parser.parse_args(argv)
    os.umask(0o077)
    # Credential values to remove from logs and reports, filled as they are read.
    hidden = set()
    set_up_logging(hidden)
    log = logging.getLogger("markai_crawler")
    try:
        config = load_config(args.config)
        if args.command == "check-config":
            print(f"OK: mode {config.mode}, {len(config.repositories)} repositories")
            return 0
        if args.state_dir:
            config = replace(config, state_dir=args.state_dir.resolve())
        if args.dry_run:
            config = replace(config, mode="dry-run")
        if missing := set(args.repository) - {r.name for r in config.repositories}:
            raise ConfigError(f"not configured: {', '.join(sorted(missing))}")
        chosen = [
            r for r in config.repositories if not args.repository or r.name in args.repository
        ]
        data = crawl(config, build(config, hidden), config.state_dir, chosen)
    except ConfigError as error:
        log.error("configuration error", extra={"detail": str(error)})
        return EXIT_CONFIG
    except Locked as error:
        log.warning("skipped", extra={"detail": str(error)})
        return EXIT_LOCKED
    except Exception as error:
        log.error("run failed", extra={"detail": f"{type(error).__name__}: {error}"})
        return EXIT_FAILED
    print(Path(data["report_dir"]) / "report.md")
    return EXIT_FAILED if any(r["status"] == "failed" for r in data["repositories"]) else 0
