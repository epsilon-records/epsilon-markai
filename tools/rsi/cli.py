# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
"""Command line entry point: ``python -m rsi <command>``.

Commands mirror the pipeline: ``ingest`` reads the sources, ``list`` shows the
deduped entries, ``score`` ranks them, ``route`` maps them to targets, and
``demo`` runs the whole loop and writes one proposal with its handoffs. Every
command takes ``--json`` for machine-readable output.
"""

import argparse
import json
import sys

from rsi.adapters import SubprocessRunner
from rsi.config import ConfigError, load_config
from rsi.pipeline import describe, ingest, ranked, run_demo
from rsi.route import route_entry
from rsi.store import Store


def _emit(payload, as_json, text):
    if as_json:
        json.dump(payload, sys.stdout, indent=2, sort_keys=True)
        sys.stdout.write("\n")
    else:
        sys.stdout.write(text + "\n")


def _entry_json(entry, score, inputs):
    return {
        "signature": entry.signature,
        "summary": entry.summary(),
        "source": entry.source,
        "repo": entry.repo,
        "workflow": entry.workflow,
        "job": entry.job,
        "step": entry.step,
        "error_kind": entry.error_kind,
        "message": entry.message,
        "count": entry.count,
        "first_seen": entry.first_seen,
        "last_seen": entry.last_seen,
        "evidence": entry.evidence,
        "paths": entry.paths,
        "score": score,
        "score_inputs": inputs,
    }


def _resolve(args):
    config = load_config(args.config) if args.config else load_config()
    directory = args.store or config.store.directory
    return config, Store(directory)


def command_ingest(args):
    config, store = _resolve(args)
    record = ingest(config, store, SubprocessRunner(), sources=args.source)
    _emit(record, args.json, _ingest_text(record))
    return 0


def _ingest_text(record):
    lines = [
        f"ingested {record['collected']} events, {record['new']} new, "
        f"{record['duplicates']} already seen",
    ]
    lines.extend(f"  {name}: {count}" for name, count in sorted(record["per_source"].items()))
    return "\n".join(lines)


def command_list(args):
    config, store = _resolve(args)
    rows = ranked(config, store)
    if args.min_count:
        rows = [row for row in rows if row[0].count >= args.min_count]
    payload = [_entry_json(entry, score, inputs) for entry, score, inputs in rows]
    text = (
        "\n".join(f"{entry.signature}  x{entry.count:<3} {entry.summary()}" for entry, _, _ in rows)
        or "no entries; run ingest first"
    )
    _emit(payload, args.json, text)
    return 0


def command_score(args):
    config, store = _resolve(args)
    rows = ranked(config, store)
    payload = [_entry_json(entry, score, inputs) for entry, score, inputs in rows]
    text = "\n".join(describe(entry, score, inputs, config) for entry, score, inputs in rows)
    _emit(payload, args.json, text or "no entries; run ingest first")
    return 0


def command_route(args):
    config, store = _resolve(args)
    payload = []
    lines = []
    for entry, score, inputs in ranked(config, store):
        decision = route_entry(entry, config)
        payload.append(
            {
                **_entry_json(entry, score, inputs),
                "route": {
                    "action": decision.action,
                    "target": decision.target,
                    "owner": decision.owner,
                    "matched": decision.matched,
                    "reason": decision.reason,
                },
            }
        )
        lines.append(
            f"{entry.signature} -> {decision.action} {decision.target or '(none)'} "
            f"owner={decision.owner or '(unassigned)'} ({decision.matched})"
        )
    _emit(payload, args.json, "\n".join(lines) or "no entries; run ingest first")
    return 0


def command_demo(args):
    config, store = _resolve(args)
    if args.ingest:
        ingest(config, store, SubprocessRunner(), sources=args.source)
    record = run_demo(config, store, execute_approval=args.execute_approval)
    _emit(record, args.json, _demo_text(record))
    return 0


def _demo_text(record):
    if record.get("status") != "proposed":
        return f"demo: {record.get('status')} — {record.get('note', '')}"
    route = record["route"]
    lines = [
        f"demo: {record['summary']}",
        f"signature: {record['signature']} (score {record['score']})",
        f"route: {route['action']} -> {route['target']} owner={route['owner'] or '(unassigned)'}",
        f"remediation: {record['remediation']}",
        f"approval: {record['approval']}",
    ]
    if record["skipped"]:
        lines.append("skipped as not code-fixable:")
        lines.extend(f"  {item['signature']} {item['summary']}" for item in record["skipped"])
    lines.extend(["", record["proposal"]["description"]])
    return "\n".join(lines)


def build_parser():
    parser = argparse.ArgumentParser(prog="rsi", description=__doc__)
    parser.add_argument("--config", help="path to the TOML configuration")
    parser.add_argument("--store", help="override the store directory")
    commands = parser.add_subparsers(dest="command", required=True)

    ingest_parser = commands.add_parser("ingest", help="read the sources and append events")
    ingest_parser.add_argument("--source", action="append", default=[], help="limit to one source")
    ingest_parser.add_argument("--json", action="store_true")
    ingest_parser.set_defaults(func=command_ingest)

    list_parser = commands.add_parser("list", help="show deduped entries")
    list_parser.add_argument("--min-count", type=int, default=0)
    list_parser.add_argument("--json", action="store_true")
    list_parser.set_defaults(func=command_list)

    score_parser = commands.add_parser("score", help="show ranked entries")
    score_parser.add_argument("--json", action="store_true")
    score_parser.set_defaults(func=command_score)

    route_parser = commands.add_parser("route", help="show the target and action for each entry")
    route_parser.add_argument("--json", action="store_true")
    route_parser.set_defaults(func=command_route)

    demo_parser = commands.add_parser("demo", help="run the whole loop and write one proposal")
    demo_parser.add_argument("--ingest", action="store_true", help="ingest before running the demo")
    demo_parser.add_argument(
        "--source", action="append", default=[], help="limit ingest to a source"
    )
    demo_parser.add_argument(
        "--execute-approval",
        action="store_true",
        help="actually file the approval item (default: build the command only)",
    )
    demo_parser.add_argument("--json", action="store_true")
    demo_parser.set_defaults(func=command_demo)
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except ConfigError as error:
        print(f"rsi: {error}", file=sys.stderr)
        return 2
