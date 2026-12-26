# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
"""The CLI on a temporary store: no network, no credentials and no real ledger."""

import json

from model_router.cli import main


def run(capsys, *argv):
    assert main(list(argv)) == 0
    return json.loads(capsys.readouterr().out)


def test_decide_json_falls_back_under_a_tight_budget(tmp_path, capsys):
    payload = run(
        capsys,
        "--store",
        str(tmp_path),
        "decide",
        "--ledger",
        "synthetic",
        "--balance",
        "0.3",
        "--task-type",
        "code",
        "--json",
    )
    assert payload["status"] == "fallback"
    assert payload["selection"]["estimated_cost_usd"] <= 0.3 + 1e-9
    assert payload["selection"]["launch"]["model"]
    assert payload["run_id"] == "default"


def test_decide_stub_never_blocks(tmp_path, capsys):
    payload = run(capsys, "--store", str(tmp_path), "decide", "--json")
    assert payload["status"] == "selected"
    assert payload["budget"]["ledger"] == "stub"


def test_demo_runs_both_scenarios_and_writes_a_report(tmp_path, capsys):
    payload = run(capsys, "--store", str(tmp_path), "demo", "--json")
    scenarios = payload["scenarios"]
    assert [row["scenario"] for row in scenarios] == ["under budget", "nearly exhausted"]
    assert scenarios[0]["status"] == "selected"
    assert scenarios[1]["status"] == "fallback"
    assert payload["metrics"]["totals"]["fallbacks"] == 1
    assert (tmp_path / "decisions.jsonl").exists()
    assert (tmp_path / "metrics.jsonl").exists()


def test_report_reads_the_decision_log(tmp_path, capsys):
    run(capsys, "--store", str(tmp_path), "demo", "--json")
    summary = run(capsys, "--store", str(tmp_path), "report", "--json")
    assert summary["decisions"] == 2
    assert summary["runs"]["demo-run"]["decisions"] == 2
    assert summary["totals"]["average_quality_rank"] is not None


def test_report_on_an_empty_store(tmp_path, capsys):
    summary = run(capsys, "--store", str(tmp_path), "report", "--json")
    assert summary["decisions"] == 0
    assert summary["totals"]["estimated_cost_usd"] == 0.0


def test_output_is_strict_json(tmp_path, capsys):
    assert main(["--store", str(tmp_path), "decide", "--json"]) == 0
    out = capsys.readouterr().out
    assert "Infinity" not in out
    json.loads(out, parse_constant=lambda value: (_ for _ in ()).throw(ValueError(value)))
