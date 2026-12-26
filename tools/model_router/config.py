# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
"""Load and validate the model router configuration.

The file is TOML. Unknown keys are errors, so a typo cannot silently drop a
candidate model or a quota source. Every setting has a documented default, and
the shipped example in ``config/router.toml`` is the reference.

No secret belongs in the configuration. A quota source names the environment
variable or secret that holds a key or a published balance; the router never
reads the value into a decision record.
"""

import tomllib
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_CONFIG = Path(__file__).resolve().parent / "config" / "router.toml"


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


def _number(data, key, where, default):
    value = data.pop(key, default)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
        raise ConfigError(f"{where}.{key} must be a non-negative number")
    return float(value)


def _mapping(data, key, where, default=None):
    value = data.pop(key, dict(default or {}))
    if not isinstance(value, dict) or not all(
        isinstance(k, str) and isinstance(v, (int, float)) and not isinstance(v, bool)
        for k, v in value.items()
    ):
        raise ConfigError(f"{where}.{key} must map names to numbers")
    return {k: float(v) for k, v in value.items()}


def _nested_mapping(data, key, where):
    value = data.pop(key, {})
    if not isinstance(value, dict):
        raise ConfigError(f"{where}.{key} must be a table of tables")
    result = {}
    for name, inner in value.items():
        if not isinstance(inner, dict) or not all(
            isinstance(k, str) and isinstance(v, (int, float)) and not isinstance(v, bool)
            for k, v in inner.items()
        ):
            raise ConfigError(f"{where}.{key}.{name} must map names to numbers")
        result[name] = {k: float(v) for k, v in inner.items()}
    return result


@dataclass(frozen=True)
class StoreSettings:
    directory: Path


@dataclass(frozen=True)
class BudgetSettings:
    per_task_cap_usd: float = 2.0
    per_run_cap_usd: float = 8.0
    effort_multiplier: dict = field(default_factory=lambda: {"low": 0.6, "medium": 1.0})


@dataclass(frozen=True)
class PolicySettings:
    quality_weight: float = 1.0
    latency_weight: float = 0.4
    cost_weight: float = 0.8
    quality_rank: dict = field(default_factory=lambda: {"frontier": 4, "economy": 1})
    latency_rank: dict = field(default_factory=lambda: {"fast": 3, "slow": 1})
    task_type: dict = field(default_factory=dict)


@dataclass(frozen=True)
class LaunchSettings:
    agents: tuple = ("claude", "codex", "pi")
    efforts: tuple = ("low", "medium", "high", "max")


@dataclass(frozen=True)
class ModelCandidate:
    name: str
    provider: str
    agent: str
    model: str
    cost_per_unit_usd: float
    latency_class: str
    quality_class: str
    quota_source: str = "none"
    effort: str = ""
    efforts: tuple = ()
    notes: str = ""


@dataclass(frozen=True)
class QuotaSource:
    name: str
    key_env: str = ""
    exhausted_env: str = ""
    balance_env: str = ""
    floor_usd: float = 0.0
    notes: str = ""


@dataclass(frozen=True)
class Config:
    store: StoreSettings
    budget: BudgetSettings = field(default_factory=BudgetSettings)
    policy: PolicySettings = field(default_factory=PolicySettings)
    launch: LaunchSettings = field(default_factory=LaunchSettings)
    models: tuple = ()
    quota_sources: tuple = ()


_MODEL_KEYS = {
    "name",
    "provider",
    "agent",
    "model",
    "cost_per_unit_usd",
    "latency_class",
    "quality_class",
    "quota_source",
    "effort",
    "efforts",
    "notes",
}
_QUOTA_KEYS = {
    "name",
    "key_env",
    "exhausted_env",
    "balance_env",
    "floor_usd",
    "notes",
}


def _models(raw, where):
    models = []
    for index, item in enumerate(raw):
        if not isinstance(item, dict):
            raise ConfigError(f"{where}[{index}] must be a table")
        data = dict(item)
        _done({k: v for k, v in data.items() if k not in _MODEL_KEYS}, f"{where}[{index}]")
        models.append(
            ModelCandidate(
                name=_string(data, "name", f"{where}[{index}]"),
                provider=_string(data, "provider", f"{where}[{index}]"),
                agent=_string(data, "agent", f"{where}[{index}]"),
                model=_string(data, "model", f"{where}[{index}]"),
                cost_per_unit_usd=_number(data, "cost_per_unit_usd", f"{where}[{index}]", 0.0),
                latency_class=_string(data, "latency_class", f"{where}[{index}]"),
                quality_class=_string(data, "quality_class", f"{where}[{index}]"),
                quota_source=_string(data, "quota_source", f"{where}[{index}]", "none"),
                effort=str(data.get("effort", "")),
                efforts=_strings(data, "efforts", f"{where}[{index}]"),
                notes=str(data.get("notes", "")),
            )
        )
    return tuple(models)


def _quota_sources(raw, where):
    sources = []
    for index, item in enumerate(raw):
        if not isinstance(item, dict):
            raise ConfigError(f"{where}[{index}] must be a table")
        data = dict(item)
        _done({k: v for k, v in data.items() if k not in _QUOTA_KEYS}, f"{where}[{index}]")
        sources.append(
            QuotaSource(
                name=_string(data, "name", f"{where}[{index}]"),
                key_env=str(data.get("key_env", "")),
                exhausted_env=str(data.get("exhausted_env", "")),
                balance_env=str(data.get("balance_env", "")),
                floor_usd=_number(data, "floor_usd", f"{where}[{index}]", 0.0),
                notes=str(data.get("notes", "")),
            )
        )
    return tuple(sources)


def _validate_models(config):
    """A model, its classes, its quota source and its launch options must resolve."""
    quality = set(config.policy.quality_rank)
    latency = set(config.policy.latency_rank)
    agents = set(config.launch.agents)
    efforts = set(config.launch.efforts)
    sources = {source.name for source in config.quota_sources}
    names = set()
    for model in config.models:
        where = f"models.{model.name}"
        if model.name in names:
            raise ConfigError(f"{where} is declared twice")
        names.add(model.name)
        if model.quality_class not in quality:
            raise ConfigError(f"{where}.quality_class is not in policy.quality_rank")
        if model.latency_class not in latency:
            raise ConfigError(f"{where}.latency_class is not in policy.latency_rank")
        if model.agent not in agents:
            raise ConfigError(f"{where}.agent is not in launch.agents")
        if model.effort and model.effort not in efforts:
            raise ConfigError(f"{where}.effort is not in launch.efforts")
        unknown = [effort for effort in model.efforts if effort not in efforts]
        if unknown:
            raise ConfigError(f"{where}.efforts has unknown values: {', '.join(unknown)}")
        if model.quota_source != "none" and model.quota_source not in sources:
            raise ConfigError(f"{where}.quota_source is not declared in quota_sources")


def parse_config(data, base_dir=None):
    """Build a Config from already-parsed TOML data."""
    data = dict(data)
    store_data = _table(data, "store", "")
    directory = _string(store_data, "directory", "store")
    _done(store_data, "store")
    directory_path = Path(directory)
    if base_dir is not None and not directory_path.is_absolute():
        directory_path = base_dir / directory_path

    budget_data = _table(data, "budget", "")
    budget = BudgetSettings(
        per_task_cap_usd=_number(budget_data, "per_task_cap_usd", "budget", 2.0),
        per_run_cap_usd=_number(budget_data, "per_run_cap_usd", "budget", 8.0),
        effort_multiplier=_mapping(
            budget_data, "effort_multiplier", "budget", {"low": 0.6, "medium": 1.0}
        ),
    )
    _done(budget_data, "budget")

    policy_data = _table(data, "policy", "")
    policy = PolicySettings(
        quality_weight=_number(policy_data, "quality_weight", "policy", 1.0),
        latency_weight=_number(policy_data, "latency_weight", "policy", 0.4),
        cost_weight=_number(policy_data, "cost_weight", "policy", 0.8),
        quality_rank=_mapping(
            policy_data, "quality_rank", "policy", {"frontier": 4.0, "economy": 1.0}
        ),
        latency_rank=_mapping(policy_data, "latency_rank", "policy", {"fast": 3.0, "slow": 1.0}),
        task_type=_nested_mapping(policy_data, "task_type", "policy"),
    )
    _done(policy_data, "policy")

    launch_data = _table(data, "launch", "")
    launch = LaunchSettings(
        agents=_strings(launch_data, "agents", "launch", ("claude", "codex", "pi")),
        efforts=_strings(launch_data, "efforts", "launch", ("low", "medium", "high", "max")),
    )
    _done(launch_data, "launch")

    models = _models(data.pop("models", []), "models")
    quota_sources = _quota_sources(data.pop("quota_sources", []), "quota_sources")
    _done(data, "config")

    config = Config(
        store=StoreSettings(directory=directory_path),
        budget=budget,
        policy=policy,
        launch=launch,
        models=models,
        quota_sources=quota_sources,
    )
    _validate_models(config)
    return config


def load_config(path=DEFAULT_CONFIG):
    path = Path(path)
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ConfigError(f"configuration not found: {path}") from None
    except tomllib.TOMLDecodeError as error:
        raise ConfigError(f"configuration is not valid TOML: {error}") from None
    return parse_config(data, base_dir=path.resolve().parent)
