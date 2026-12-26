# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
"""Load and validate the RSI inbox configuration.

The file is TOML. Unknown keys are errors, so a typo cannot silently disable a
source. Every setting has a documented default, and the shipped example in
``config/rsi.toml`` is the reference.
"""

import tomllib
from dataclasses import dataclass, field, fields
from pathlib import Path

DEFAULT_CONFIG = Path(__file__).resolve().parent / "config" / "rsi.toml"


class ConfigError(ValueError):
    """The configuration is missing, malformed or unsafe."""


def _table(data, name, where):
    value = data.pop(name, None)
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ConfigError(f"[{where}{name}] must be a table")
    return dict(value)


def _done(data, where):
    if data:
        raise ConfigError(f"unknown setting in {where}: {', '.join(sorted(data))}")


def _string(data, key, where, default=None):
    value = data.pop(key, default)
    if not isinstance(value, str) or not value:
        raise ConfigError(f"{where}.{key} must be a non-empty string")
    return value


def _strings(data, key, where, default=()):
    value = data.pop(key, list(default))
    if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
        raise ConfigError(f"{where}.{key} must be a list of strings")
    return tuple(value)


def _integer(data, key, where, default):
    value = data.pop(key, default)
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ConfigError(f"{where}.{key} must be a non-negative integer")
    return value


def _number(data, key, where, default):
    value = data.pop(key, default)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
        raise ConfigError(f"{where}.{key} must be a non-negative number")
    return float(value)


def _mapping(data, key, where, default):
    value = data.pop(key, dict(default))
    if not isinstance(value, dict) or not all(
        isinstance(k, str) and isinstance(v, (int, float)) and not isinstance(v, bool)
        for k, v in value.items()
    ):
        raise ConfigError(f"{where}.{key} must map names to numbers")
    return {k: float(v) for k, v in value.items()}


@dataclass(frozen=True)
class StoreSettings:
    directory: Path


@dataclass(frozen=True)
class GitHubSource:
    enabled: bool = True
    repos: tuple = ()
    limit: int = 60
    max_failed_runs: int = 25
    exclude_workflows: tuple = ()
    lookback_days: int = 30


@dataclass(frozen=True)
class OrcaSource:
    enabled: bool = True
    command: tuple = ("orca", "orchestration", "inbox", "--json", "--limit", "400")
    types: tuple = ("escalation", "worker_done")
    limit: int = 400


@dataclass(frozen=True)
class ScoreSettings:
    default_severity: float = 2.0
    default_tractability: float = 0.5
    frequency_cap: int = 20
    severity: dict = field(default_factory=dict)
    tractability: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Route:
    action: str = "orca_item"
    target: str = ""
    owner: str = ""
    source: str = ""
    repo: str = ""
    workflow: str = ""
    signature: str = ""
    reason: str = ""
    proposed_fix: str = ""
    blast_radius: str = ""
    rollback: str = ""

    def matches(self, entry):
        return (
            (not self.source or self.source == entry.source)
            and (not self.repo or self.repo == entry.repo)
            and (not self.workflow or self.workflow == entry.workflow)
            and (not self.signature or self.signature == entry.signature)
        )


@dataclass(frozen=True)
class Integrations:
    # Which adapter implements the remediation handoff (item 736).
    remediation: str = "stub"
    # Which adapter implements the human approval gate (item 897).
    approval: str = "stub"
    owner: str = ""


@dataclass(frozen=True)
class Config:
    store: StoreSettings
    github: GitHubSource = field(default_factory=GitHubSource)
    orca: OrcaSource = field(default_factory=OrcaSource)
    score: ScoreSettings = field(default_factory=ScoreSettings)
    routes: tuple = ()
    integrations: Integrations = field(default_factory=Integrations)


def _routes(raw, where):
    routes = []
    for index, item in enumerate(raw):
        if not isinstance(item, dict):
            raise ConfigError(f"{where}[{index}] must be a table")
        data = dict(item)
        known = {f.name for f in fields(Route)}
        _done({k: v for k, v in data.items() if k not in known}, f"{where}[{index}]")
        route = Route(
            action=data.get("action", "orca_item"),
            target=str(data.get("target", "")),
            owner=str(data.get("owner", "")),
            source=str(data.get("source", "")),
            repo=str(data.get("repo", "")),
            workflow=str(data.get("workflow", "")),
            signature=str(data.get("signature", "")),
            reason=str(data.get("reason", "")),
            proposed_fix=str(data.get("proposed_fix", "")),
            blast_radius=str(data.get("blast_radius", "")),
            rollback=str(data.get("rollback", "")),
        )
        if route.action not in ("orca_item", "propose_pr"):
            raise ConfigError(f"{where}[{index}].action must be orca_item or propose_pr")
        routes.append(route)
    return tuple(routes)


def parse_config(data, base_dir=None):
    """Build a Config from already-parsed TOML data."""
    data = dict(data)
    store_data = _table(data, "store", "")
    directory = _string(store_data, "directory", "store")
    _done(store_data, "store")
    directory_path = Path(directory)
    if base_dir is not None and not directory_path.is_absolute():
        directory_path = base_dir / directory_path

    github_data = _table(data, "github", "")
    github = GitHubSource(
        enabled=bool(github_data.pop("enabled", True)),
        repos=_strings(github_data, "repos", "github"),
        limit=_integer(github_data, "limit", "github", 60),
        max_failed_runs=_integer(github_data, "max_failed_runs", "github", 25),
        exclude_workflows=_strings(github_data, "exclude_workflows", "github"),
        lookback_days=_integer(github_data, "lookback_days", "github", 30),
    )
    _done(github_data, "github")

    orca_data = _table(data, "orca", "")
    orca = OrcaSource(
        enabled=bool(orca_data.pop("enabled", True)),
        command=_strings(
            orca_data,
            "command",
            "orca",
            ("orca", "orchestration", "inbox", "--json", "--limit", "400"),
        ),
        types=_strings(orca_data, "types", "orca", ("escalation", "worker_done")),
        limit=_integer(orca_data, "limit", "orca", 400),
    )
    _done(orca_data, "orca")

    score_data = _table(data, "score", "")
    score = ScoreSettings(
        default_severity=_number(score_data, "default_severity", "score", 2.0),
        default_tractability=_number(score_data, "default_tractability", "score", 0.5),
        frequency_cap=_integer(score_data, "frequency_cap", "score", 20),
        severity=_mapping(score_data, "severity", "score", {}),
        tractability=_mapping(score_data, "tractability", "score", {}),
    )
    _done(score_data, "score")

    routes = _routes(data.pop("routes", []), "routes")

    integrations_data = _table(data, "integrations", "")
    integrations = Integrations(
        remediation=_string(integrations_data, "remediation", "integrations", "stub"),
        approval=_string(integrations_data, "approval", "integrations", "stub"),
        owner=_string(integrations_data, "owner", "integrations", ""),
    )
    _done(integrations_data, "integrations")

    _done(data, "config")
    return Config(
        store=StoreSettings(directory=directory_path),
        github=github,
        orca=orca,
        score=score,
        routes=routes,
        integrations=integrations,
    )


def load_config(path=DEFAULT_CONFIG):
    path = Path(path)
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ConfigError(f"configuration not found: {path}") from None
    except tomllib.TOMLDecodeError as error:
        raise ConfigError(f"configuration is not valid TOML: {error}") from None
    return parse_config(data, base_dir=path.resolve().parent)
