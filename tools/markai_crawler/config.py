# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
"""Load and strictly validate the TOML configuration."""

import re
import tomllib
from dataclasses import dataclass, field, fields
from pathlib import Path

from markai_crawler.paths import path_problem

SUPPORTED_COMMANDS = ("/update_docs",)
_REPOSITORY = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_][A-Za-z0-9._-]*")
_BRANCH = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._/-]*")


class ConfigError(ValueError):
    """The configuration is missing, malformed or unsafe."""


@dataclass(frozen=True)
class Limits:
    """Ceilings on AI use. One set covers the run, another each repository."""

    calls: int
    tokens: int
    usd: float
    passes: int
    seconds: int


@dataclass(frozen=True)
class ScanLimits:
    file_bytes: int = 512_000
    files: int = 20_000
    total_bytes: int = 32_000_000
    include_depth: int = 8
    includes: int = 200
    instructions: int = 50


@dataclass(frozen=True)
class EditLimits:
    files: int = 10
    file_bytes: int = 200_000
    changed_bytes: int = 200_000


@dataclass(frozen=True)
class Storage:
    cache_bytes: int = 1_000_000_000
    min_free_bytes: int = 2_000_000_000
    keep_reports: int = 60


@dataclass(frozen=True)
class Pricing:
    """Highest accepted price in USD per million tokens. Dearer hosts are not used."""

    input: float
    output: float


@dataclass(frozen=True)
class Agent:
    provider: str = "none"
    model: str = ""
    effort: str = "high"
    # Accept only hosts with zero data retention. Hosts that collect data are
    # never accepted, whatever this says.
    zdr: bool = True
    max_output_tokens: int = 32_000
    request_seconds: int = 600
    credential: str = "markai-crawler.openrouter-api-key"
    pricing: Pricing | None = None


@dataclass(frozen=True)
class GitHubSettings:
    # "credential" reads a systemd credential, "gh" uses the caller's gh login.
    auth: str = "credential"
    credential: str = "markai-crawler.github-token"


@dataclass(frozen=True)
class Repository:
    name: str
    branch: str
    allowed_commands: tuple[str, ...]
    instruction_globs: tuple[str, ...]
    doc_globs: tuple[str, ...]
    exclude_globs: tuple[str, ...]
    allowed_link_hosts: tuple[str, ...]
    limits: Limits


@dataclass(frozen=True)
class Config:
    mode: str
    state_dir: Path
    branch_prefix: str
    run_limits: Limits
    repositories: tuple[Repository, ...]
    scan: ScanLimits = field(default_factory=ScanLimits)
    edits: EditLimits = field(default_factory=EditLimits)
    storage: Storage = field(default_factory=Storage)
    agent: Agent = field(default_factory=Agent)
    github: GitHubSettings = field(default_factory=GitHubSettings)

    @property
    def writes(self):
        return self.mode == "write"


def _table(data, name, required=False):
    value = data.pop(name, None)
    if value is None:
        if required:
            raise ConfigError(f"missing [{name}]")
        return {}
    if not isinstance(value, dict):
        raise ConfigError(f"[{name}] must be a table")
    return dict(value)


def _done(data, where):
    if data:
        raise ConfigError(f"unknown setting in {where}: {', '.join(sorted(data))}")


def _numbers(cls, data, where):
    """Build a dataclass whose fields are all positive numbers."""
    known = {f.name: f.type for f in fields(cls)}
    _done({k: v for k, v in data.items() if k not in known}, where)
    for key, value in data.items():
        kinds = (int, float) if known[key] in (float, "float") else (int,)
        if isinstance(value, bool) or not isinstance(value, kinds) or not 0 < value < 1e15:
            raise ConfigError(f"{where}.{key} must be a positive number")
    try:
        return cls(**data)
    except TypeError as error:
        raise ConfigError(f"{where}: {error}") from None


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


def _choice(value, options, where):
    if value not in options:
        raise ConfigError(f"{where} must be one of: {', '.join(options)}")
    return value


def _branch(value, where):
    if (
        not _BRANCH.fullmatch(value)
        or ".." in value
        or "//" in value
        or value.endswith(("/", ".", ".lock"))
    ):
        raise ConfigError(f"{where} is not a safe branch name")
    return value


def _repository(data, defaults, index):
    where = f"repositories[{index}]"
    if not isinstance(data, dict):
        raise ConfigError(f"{where} must be a table")
    data = dict(data)
    name = _string(data, "name", where)
    if not _REPOSITORY.fullmatch(name):
        raise ConfigError(f"{where}.name must look like owner/repository")
    limits = _numbers(Limits, {**defaults, **_table(data, "limits")}, f"{where}.limits")
    commands = _strings(data, "allowed_commands", where)
    for command in commands:
        _choice(command, SUPPORTED_COMMANDS, f"{where}.allowed_commands")
    globs = {
        "instruction_globs": _strings(data, "instruction_globs", where, ("**/*.md", "**/*.ma")),
        "doc_globs": _strings(data, "doc_globs", where),
        "exclude_globs": _strings(data, "exclude_globs", where),
    }
    for key, patterns in globs.items():
        for pattern in patterns:
            if problem := path_problem(pattern):
                raise ConfigError(f"{where}.{key}: {problem}")
    repository = Repository(
        name=name,
        branch=_branch(_string(data, "branch", where), f"{where}.branch"),
        allowed_commands=commands,
        allowed_link_hosts=tuple(h.lower() for h in _strings(data, "allowed_link_hosts", where)),
        limits=limits,
        **globs,
    )
    _done(data, where)
    return repository


def parse_config(data):
    data = dict(data)
    mode = _choice(data.pop("mode", "dry-run"), ("dry-run", "write"), "mode")
    state_dir = Path(_string(data, "state_dir", "config", "/var/lib/markai-crawler"))
    if not state_dir.is_absolute():
        raise ConfigError("state_dir must be absolute")
    prefix = _branch(_string(data, "branch_prefix", "config", "markai-crawler"), "branch_prefix")

    limits = _table(data, "limits", required=True)
    run_limits = _numbers(Limits, _table(limits, "run", required=True), "limits.run")
    per_repository = _table(limits, "repository", required=True)
    _done(limits, "[limits]")

    agent = _table(data, "agent")
    pricing = _table(agent, "pricing")
    sizes = {k: agent.pop(k) for k in ("max_output_tokens", "request_seconds") if k in agent}
    for key, value in sizes.items():
        if type(value) is not int or value <= 0:
            raise ConfigError(f"agent.{key} must be a positive number")
    settings = Agent(
        provider=_choice(agent.pop("provider", "none"), ("none", "openrouter"), "agent.provider"),
        model=agent.pop("model", ""),
        effort=_choice(
            agent.pop("effort", Agent.effort),
            ("none", "minimal", "low", "medium", "high", "xhigh", "max"),
            "agent.effort",
        ),
        zdr=agent.pop("zdr", True),
        credential=_string(agent, "credential", "agent", Agent.credential),
        pricing=_numbers(Pricing, pricing, "agent.pricing") if pricing else None,
        **sizes,
    )
    _done(agent, "[agent]")
    if not isinstance(settings.zdr, bool):
        raise ConfigError("agent.zdr must be true or false")
    if settings.provider == "openrouter" and not (
        isinstance(settings.model, str) and settings.model and settings.pricing
    ):
        raise ConfigError("agent.model and agent.pricing are required for the openrouter provider")

    github = _table(data, "github")
    github_settings = GitHubSettings(
        auth=_choice(github.pop("auth", "credential"), ("credential", "gh"), "github.auth"),
        credential=_string(github, "credential", "github", GitHubSettings.credential),
    )
    _done(github, "[github]")
    for name in (settings.credential, github_settings.credential):
        if "/" in name or name.startswith("."):
            raise ConfigError("credential settings are systemd credential names, not paths")

    entries = data.pop("repositories", None)
    if not isinstance(entries, list) or not entries:
        raise ConfigError("at least one [[repositories]] entry is required")
    repositories = tuple(_repository(r, per_repository, i) for i, r in enumerate(entries))
    names = [r.name.lower() for r in repositories]
    if len(set(names)) != len(names):
        raise ConfigError("a repository is listed twice")
    for repository in repositories:
        if (repository.branch + "/").startswith(prefix + "/"):
            raise ConfigError("branch_prefix must not cover a default branch")

    config = Config(
        mode=mode,
        state_dir=state_dir,
        branch_prefix=prefix,
        run_limits=run_limits,
        repositories=repositories,
        agent=settings,
        github=github_settings,
        scan=_numbers(ScanLimits, _table(data, "scan"), "scan"),
        edits=_numbers(EditLimits, _table(data, "edits"), "edits"),
        storage=_numbers(Storage, _table(data, "storage"), "storage"),
    )
    _done(data, "the top level")
    if config.scan.include_depth > 50:
        raise ConfigError("scan.include_depth must be at most 50")
    if config.writes and settings.provider == "none":
        raise ConfigError('mode = "write" needs agent.provider = "openrouter"')
    return config


def load_config(path):
    try:
        with Path(path).open("rb") as source:
            return parse_config(tomllib.load(source))
    except OSError as error:
        raise ConfigError(f"cannot read the configuration: {error.strerror}") from None
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as error:
        raise ConfigError(f"invalid TOML: {error}") from None
