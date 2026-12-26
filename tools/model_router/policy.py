# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
"""The transparent selection policy and the budget fallback.

Selection is a documented weighted score over normalized candidate properties,
never a hidden heuristic. For one task the router:

1. Reads the quota state for each candidate's provider, so an exhausted
   OpenRouter quota removes those candidates before selection.
2. Filters by the required quality class and the accepted latency class.
3. Scores every remaining candidate::

       score = quality_weight * quality_norm
             + latency_weight * latency_norm
             - cost_weight * cost_norm
             + task_type_bonus

   where each property is normalized against the candidate set. The whole
   table, with each component and every exclusion reason, is stored beside the
   decision.
4. Enforces the per-task and per-run caps. If the preferred model does not
   fit, it tries that model at a lower effort, then the next candidate, then
   the cheapest fallback. If nothing fits, it returns a clear deferral. A task
   is never failed on budget.
"""

from dataclasses import asdict, dataclass, field

from model_router.budget import BudgetLedger


@dataclass(frozen=True)
class TaskRequest:
    """What the router needs to know about one task."""

    task_type: str = "code"
    estimated_units: float = 0.5
    min_quality: str = "economy"
    max_latency: str = "slow"
    per_task_cap_usd: float | None = None
    per_run_cap_usd: float | None = None
    run_id: str = "default"
    task_id: str = "default"
    description: str = ""

    def caps(self, config):
        """The effective per-task and per-run caps."""
        per_task = (
            self.per_task_cap_usd
            if self.per_task_cap_usd is not None
            else config.budget.per_task_cap_usd
        )
        per_run = (
            self.per_run_cap_usd
            if self.per_run_cap_usd is not None
            else config.budget.per_run_cap_usd
        )
        return per_task, per_run


@dataclass
class CandidateEvaluation:
    """One candidate model, scored and filtered, with every input kept."""

    name: str
    provider: str
    agent: str
    model: str
    quota_source: str
    quality_class: str
    latency_class: str
    effort: str
    estimated_cost_usd: float
    quality_norm: float
    latency_norm: float
    cost_norm: float
    task_bonus: float
    score: float
    eligible: bool = True
    exclusions: list = field(default_factory=list)

    def to_json(self):
        return asdict(self)


def estimate_cost(config, model, units, effort):
    """USD for ``units`` million tokens at one model and effort."""
    multiplier = 1.0
    if effort:
        multiplier = config.budget.effort_multiplier.get(effort, 1.0)
    return round(model.cost_per_unit_usd * units * multiplier, 6)


def effort_ladder(model, config):
    """The efforts to try for one model: its default, then cheaper ones.

    Lowering the effort is the smallest fallback and never changes the model or
    the provider. If the model declares no effort, the ladder is a single step.
    """
    if not model.effort:
        return [""]
    multipliers = config.budget.effort_multiplier
    base = multipliers.get(model.effort, 1.0)
    cheaper = sorted(
        (
            effort
            for effort in model.efforts
            if effort != model.effort and multipliers.get(effort, 1.0) < base
        ),
        key=lambda effort: multipliers.get(effort, 1.0),
    )
    return [model.effort, *cheaper]


def _rank(ranks, name, default=0.0):
    return float(ranks.get(name, default))


def evaluate_candidates(config, request, ledger: BudgetLedger):
    """Score and filter every configured model; return the table and its inputs.

    The context records the normalization denominators and the quota states, so
    a reader can replay the score by hand.
    """
    quality_max = (
        max(_rank(config.policy.quality_rank, c) for c in config.policy.quality_rank) or 1.0
    )
    latency_max = (
        max(_rank(config.policy.latency_rank, c) for c in config.policy.latency_rank) or 1.0
    )
    quota_states = {
        source: ledger.get_quota(source)
        for source in sorted({m.quota_source for m in config.models})
    }
    min_quality = _rank(config.policy.quality_rank, request.min_quality)
    max_latency = _rank(config.policy.latency_rank, request.max_latency)
    costs = [
        estimate_cost(config, model, request.estimated_units, model.effort)
        for model in config.models
    ]
    cost_min = min(costs) if costs else 0.0
    cost_max = max(costs) if costs else 0.0
    span = cost_max - cost_min
    task_bonuses = config.policy.task_type.get(request.task_type, {})

    evaluations = []
    for model in config.models:
        quality_rank = _rank(config.policy.quality_rank, model.quality_class)
        latency_rank = _rank(config.policy.latency_rank, model.latency_class)
        cost = estimate_cost(config, model, request.estimated_units, model.effort)
        quality_norm = quality_rank / quality_max
        latency_norm = latency_rank / latency_max
        cost_norm = (cost - cost_min) / span if span else 0.0
        bonus = float(task_bonuses.get(model.provider, task_bonuses.get(model.name, 0.0)))
        score = (
            config.policy.quality_weight * quality_norm
            + config.policy.latency_weight * latency_norm
            - config.policy.cost_weight * cost_norm
            + bonus
        )
        exclusions = []
        if quality_rank < min_quality:
            exclusions.append(
                f"quality {model.quality_class} is below required {request.min_quality}"
            )
        if latency_rank < max_latency:
            exclusions.append(
                f"latency {model.latency_class} is slower than accepted {request.max_latency}"
            )
        quota = quota_states.get(model.quota_source)
        if quota is not None and quota.exhausted:
            exclusions.append(f"quota exhausted for {model.quota_source}")
        evaluations.append(
            CandidateEvaluation(
                name=model.name,
                provider=model.provider,
                agent=model.agent,
                model=model.model,
                quota_source=model.quota_source,
                quality_class=model.quality_class,
                latency_class=model.latency_class,
                effort=model.effort,
                estimated_cost_usd=cost,
                quality_norm=round(quality_norm, 6),
                latency_norm=round(latency_norm, 6),
                cost_norm=round(cost_norm, 6),
                task_bonus=bonus,
                score=round(score, 6),
                eligible=not exclusions,
                exclusions=exclusions,
            )
        )
    evaluations.sort(
        key=lambda item: (not item.eligible, -item.score, item.estimated_cost_usd, item.name)
    )
    context = {
        "weights": {
            "quality": config.policy.quality_weight,
            "latency": config.policy.latency_weight,
            "cost": config.policy.cost_weight,
        },
        "ranks": {
            "quality": dict(config.policy.quality_rank),
            "latency": dict(config.policy.latency_rank),
        },
        "quality_max": quality_max,
        "latency_max": latency_max,
        "cost_min_usd": cost_min,
        "cost_max_usd": cost_max,
        "task_type_bonus": dict(task_bonuses),
        "quota": {source: asdict(state) for source, state in quota_states.items()},
    }
    return evaluations, context


def enforce_budget(config, request, evaluations, ledger: BudgetLedger):
    """Pick the cheapest step on the fallback ladder that fits the caps.

    Returns ``(selection, attempts)``. ``selection`` is a dict with a status of
    ``selected``, ``fallback`` or ``deferred`` and always carries the launch
    options to hand to ``orca orchestration worker-start``.
    """
    per_task_cap, per_run_cap = request.caps(config)
    balance = ledger.get_balance()
    preferred = next((item.name for item in evaluations if item.eligible), None)
    quota_excluded = [
        item.name
        for item in evaluations
        if not item.eligible
        and any("quota" in reason for reason in item.exclusions)
        and not any("quality" in reason or "latency" in reason for reason in item.exclusions)
    ]
    attempts = []
    for item in evaluations:
        if not item.eligible:
            attempts.append(
                {
                    "model": item.name,
                    "effort": item.effort,
                    "estimated_cost_usd": item.estimated_cost_usd,
                    "allowed": False,
                    "reason": "; ".join(item.exclusions),
                }
            )
            continue
        for effort in effort_ladder(_model(config, item.name), config):
            cost = estimate_cost(config, _model(config, item.name), request.estimated_units, effort)
            cap = ledger.check_cap(
                run_id=request.run_id,
                task_id=request.task_id,
                per_task_cap_usd=per_task_cap,
                per_run_cap_usd=per_run_cap,
                estimated_cost_usd=cost,
            )
            balance_ok = balance.available_usd >= cost - 1e-9
            allowed = cap.allowed and balance_ok
            reason = (
                cap.reason if balance_ok else f"balance ${balance.available_usd:.4f} below cost"
            )
            attempts.append(
                {
                    "model": item.name,
                    "effort": effort,
                    "estimated_cost_usd": cost,
                    "allowed": allowed,
                    "reason": reason,
                }
            )
            if allowed:
                fallback = item.name != preferred or effort != item.effort
                if fallback:
                    blocked = next(
                        (
                            attempt["reason"]
                            for attempt in attempts
                            if attempt["model"] == preferred and not attempt["allowed"]
                        ),
                        "it did not fit the remaining budget",
                    )
                    reason = (
                        f"preferred {preferred} did not fit ({blocked}); chose {item.name} "
                        f"at effort {effort or '(default)'}"
                    )
                    if quota_excluded:
                        reason += f"; quota exhausted removed {', '.join(quota_excluded)}"
                else:
                    reason = f"best policy score within budget: {item.name}"
                return (
                    {
                        "status": "fallback" if fallback else "selected",
                        "model": item.name,
                        "provider": item.provider,
                        "model_id": item.model,
                        "effort": effort,
                        "quality_class": item.quality_class,
                        "latency_class": item.latency_class,
                        "estimated_cost_usd": cost,
                        "fallback": fallback,
                        "launch": _launch(item, effort),
                        "reason": reason,
                    },
                    attempts,
                )
    return (
        {
            "status": "deferred",
            "model": None,
            "provider": "",
            "model_id": "",
            "effort": "",
            "quality_class": "",
            "latency_class": "",
            "estimated_cost_usd": 0.0,
            "fallback": False,
            "launch": {},
            "reason": (
                f"no eligible model fits per-task ${per_task_cap:.4f} and per-run "
                f"${per_run_cap:.4f}; deferring instead of failing the task"
            ),
        },
        attempts,
    )


def _launch(item, effort):
    """The launch options for ``orca orchestration worker-start``.

    ``--effort`` requires ``--model``, so effort is only ever emitted beside a
    model. Both values were validated against the configured, installed set.
    """
    launch = {"agent": item.agent, "model": item.model}
    if effort:
        launch["effort"] = effort
    return launch


def _model(config, name):
    for model in config.models:
        if model.name == name:
            return model
    raise KeyError(name)


def decide(config, request: TaskRequest, ledger: BudgetLedger):
    """Evaluate, enforce, and return the whole decision record (no timestamp)."""
    evaluations, context = evaluate_candidates(config, request, ledger)
    selection, attempts = enforce_budget(config, request, evaluations, ledger)
    return {
        "status": selection["status"],
        "request": asdict(request),
        "policy": context,
        "candidates": [item.to_json() for item in evaluations],
        "selection": selection,
        "attempts": attempts,
        "budget": {
            "per_task_cap_usd": request.caps(config)[0],
            "per_run_cap_usd": request.caps(config)[1],
            "balance": asdict(ledger.get_balance()),
            "usage": asdict(ledger.get_usage(run_id=request.run_id, task_id=request.task_id)),
            "ledger": getattr(ledger, "name", "unknown"),
        },
    }
