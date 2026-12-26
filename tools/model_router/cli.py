# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
"""Command line entry point: ``python -m model_router <command>``.

``decide`` selects a model and enforces the budget for one task, ``report``
folds the decision log into an owner metrics summary, and ``demo`` runs one
task twice: once under budget, once with the budget and the OpenRouter quota
nearly spent, proving the fallback fires before the task can fail.

Every command takes ``--json`` for machine-readable output.
"""

import argparse
import json
import sys

from model_router.budget import SyntheticLedger, build_ledger
from model_router.config import ConfigError, load_config
from model_router.decisions import RouterStore, build_record
from model_router.metrics import summarize
from model_router.policy import TaskRequest, decide

# The demo task, held constant across both scenarios.
DEMO_REQUEST = TaskRequest(
    task_type="code",
    estimated_units=0.5,
    min_quality="standard",
    max_latency="slow",
    per_task_cap_usd=2.0,
    per_run_cap_usd=8.0,
    run_id="demo-run",
    task_id="demo-task",
    description="Implement a small, well-specified code change.",
)


def _emit(payload, as_json, text):
    if as_json:
        json.dump(payload, sys.stdout, indent=2, sort_keys=True)
        sys.stdout.write("\n")
    else:
        sys.stdout.write(text + "\n")


def _resolve(args):
    config = load_config(args.config) if args.config else load_config()
    directory = args.store or config.store.directory
    return config, RouterStore(directory)


def _ledger(args, config):
    return build_ledger(
        args.ledger,
        config=config,
        available_usd=args.balance,
        run_usage_usd=args.run_usage,
        task_usage_usd=args.task_usage,
        exhausted_sources=args.quota_exhausted,
    )


def _request(args):
    return TaskRequest(
        task_type=args.task_type,
        estimated_units=args.units,
        min_quality=args.min_quality,
        max_latency=args.max_latency,
        per_task_cap_usd=args.per_task_cap,
        per_run_cap_usd=args.per_run_cap,
        run_id=args.run_id,
        task_id=args.task_id,
        description=args.description,
    )


def command_decide(args):
    config, store = _resolve(args)
    record = build_record(decide(config, _request(args), _ledger(args, config)), args.ledger)
    store.append_decision(record)
    _emit(record, args.json, _decide_text(record))
    return 0


def _decide_text(record):
    selection = record["selection"]
    lines = [
        f"task {record['task_id']} ({record['task_type']}): {selection['status']}",
        f"  reason: {selection['reason']}",
    ]
    if selection.get("model"):
        lines.append(
            f"  model: {selection['model']} ({selection['quality_class']}/"
            f"{selection['latency_class']}) at effort {selection['effort'] or '(default)'}"
        )
        lines.append(f"  estimated cost: ${selection['estimated_cost_usd']:.4f}")
        lines.append(
            "  launch: orca orchestration worker-start "
            + " ".join(f"--{key} {value}" for key, value in selection["launch"].items())
        )
    lines.append(
        f"  candidates considered: {len(record['candidates'])}; attempts: {len(record['attempts'])}"
    )
    return "\n".join(lines)


def command_report(args):
    config, store = _resolve(args)
    decisions = store.decisions()
    if args.run_id:
        decisions = [row for row in decisions if row.get("run_id") == args.run_id]
    summary = summarize(decisions, quality_rank=config.policy.quality_rank)
    store.append_metrics(summary)
    _emit(summary, args.json, _report_text(summary))
    return 0


def _report_text(summary):
    totals = summary["totals"]
    lines = [
        f"decisions {totals['decisions']}: {totals['selected']} selected, "
        f"{totals['fallbacks']} fallback, {totals['deferred']} deferred",
        f"estimated cost: ${totals['estimated_cost_usd']:.4f}",
        f"quality: {totals['quality']} (average rank {totals['average_quality_rank']})",
    ]
    for run_id, run in summary["runs"].items():
        lines.append(
            f"  run {run_id}: ${run['estimated_cost_usd']:.4f}, "
            f"{run['fallbacks']} fallback, {run['deferred']} deferred"
        )
    for task_id, task in summary["tasks"].items():
        lines.append(
            f"  task {task_id}: ${task['estimated_cost_usd']:.4f}, "
            f"{task['selected']} selected, {task['fallbacks']} fallback, "
            f"{task['deferred']} deferred"
        )
    return "\n".join(lines)


def command_demo(args):
    config, store = _resolve(args)
    scenarios = [
        (
            "under budget",
            SyntheticLedger(
                available_usd=25.0,
                run_usage_usd=0.0,
                task_usage_usd=0.0,
                detail="item 741 balance healthy; OpenRouter quota available",
            ),
        ),
        (
            "nearly exhausted",
            SyntheticLedger(
                available_usd=0.45,
                run_usage_usd=7.5,
                task_usage_usd=0.9,
                exhausted_sources=("openrouter",),
                detail="item 741 balance nearly spent and OpenRouter quota exhausted",
            ),
        ),
    ]
    records = []
    for label, ledger in scenarios:
        decision = decide(config, DEMO_REQUEST, ledger)
        record = build_record(decision, ledger.name)
        record["scenario"] = label
        store.append_decision(record)
        records.append(record)
    summary = summarize(records, quality_rank=config.policy.quality_rank)
    store.append_metrics(summary)
    payload = {
        "scenarios": [
            {
                "scenario": record["scenario"],
                "status": record["status"],
                "selection": record["selection"],
                "attempts": record["attempts"],
            }
            for record in records
        ],
        "metrics": summary,
    }
    _emit(payload, args.json, _demo_text(payload))
    return 0


def _demo_text(payload):
    lines = ["demo: one task, two budgets"]
    for scenario in payload["scenarios"]:
        selection = scenario["selection"]
        lines.append(
            f"  {scenario['scenario']}: {scenario['status']} -> "
            f"{selection.get('model') or '(deferred)'} "
            f"at effort {selection.get('effort') or '(default)'} "
            f"(${selection['estimated_cost_usd']:.4f})"
        )
        lines.append(f"    {selection['reason']}")
    totals = payload["metrics"]["totals"]
    lines.append(
        f"  metrics: {totals['selected']} selected, {totals['fallbacks']} fallback, "
        f"{totals['deferred']} deferred, ${totals['estimated_cost_usd']:.4f} estimated"
    )
    return "\n".join(lines)


def build_parser():
    parser = argparse.ArgumentParser(prog="model_router", description=__doc__)
    parser.add_argument("--config", help="path to the TOML configuration")
    parser.add_argument("--store", help="override the store directory")
    commands = parser.add_subparsers(dest="command", required=True)

    decide_parser = commands.add_parser("decide", help="select a model and enforce the budget")
    decide_parser.add_argument("--task-type", default="code")
    decide_parser.add_argument("--units", type=float, default=0.5, help="estimated million tokens")
    decide_parser.add_argument("--min-quality", default="economy")
    decide_parser.add_argument("--max-latency", default="slow")
    decide_parser.add_argument("--per-task-cap", type=float)
    decide_parser.add_argument("--per-run-cap", type=float)
    decide_parser.add_argument("--run-id", default="default")
    decide_parser.add_argument("--task-id", default="default")
    decide_parser.add_argument("--description", default="")
    decide_parser.add_argument("--ledger", choices=["stub", "synthetic", "env"], default="stub")
    decide_parser.add_argument("--balance", type=float, default=100.0)
    decide_parser.add_argument("--run-usage", type=float, default=0.0)
    decide_parser.add_argument("--task-usage", type=float, default=0.0)
    decide_parser.add_argument("--quota-exhausted", action="append", default=[], help="repeatable")
    decide_parser.add_argument("--json", action="store_true")
    decide_parser.set_defaults(func=command_decide)

    report_parser = commands.add_parser("report", help="cost and quality summary per run and task")
    report_parser.add_argument("--run-id", default="")
    report_parser.add_argument("--json", action="store_true")
    report_parser.set_defaults(func=command_report)

    demo_parser = commands.add_parser("demo", help="one task under budget, then nearly exhausted")
    demo_parser.add_argument("--json", action="store_true")
    demo_parser.set_defaults(func=command_demo)
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except ConfigError as error:
        print(f"model_router: {error}", file=sys.stderr)
        return 2
