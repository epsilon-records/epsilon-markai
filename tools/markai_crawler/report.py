# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
"""Structured logs and the JSON and Markdown report of a run."""

import json
import logging
from collections import Counter
from datetime import UTC, datetime

from markai_crawler.secretscan import redact
from markai_crawler.state import write_private

_STANDARD = set(vars(logging.makeLogRecord({}))) | {"message", "asctime", "taskName"}


def clean(value, hidden=()):
    """Redact every string, including the exact credential values in hidden."""
    if isinstance(value, dict):
        return {str(k): clean(v, hidden) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [clean(v, hidden) for v in value]
    return redact(value, hidden) if isinstance(value, str) else value


class JsonFormatter(logging.Formatter):
    def __init__(self, hidden=()):
        super().__init__()
        self._hidden = hidden

    def format(self, record):
        entry = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname.lower(),
            "event": record.getMessage(),
            **{k: v for k, v in vars(record).items() if k not in _STANDARD},
        }
        return json.dumps(clean(entry, self._hidden), default=str)


def write(state_dir, data, hidden=()):
    """Save both reports and return the redacted data."""
    data = clean(data, hidden)
    folder = state_dir / "reports" / data["run"]
    write_private(folder / "report.json", json.dumps(data, indent=2) + "\n")
    write_private(folder / "report.md", markdown(data))
    data["report_dir"] = str(folder)
    return data


def _code(text):
    text = "".join(c if c.isprintable() else "?" for c in str(text)).replace("`", "'")
    return f"`{text}`"


def _mb(size):
    return f"{size / 1e6:.1f} MB"


def markdown(data):
    memory, usage = data["peak_memory_bytes"], data["usage"]
    lines = [
        f"# MarkAI crawler run {data['run']}",
        "",
        f"- Mode: {data['mode']}",
        f"- Time: {usage['seconds']} s",
        f"- AI use: {usage['calls']} calls, {usage['tokens']} tokens, ${usage['usd']:.4f}",
        f"- Peak memory: crawler {_mb(memory['crawler'])}, "
        f"largest child process {_mb(memory['largest_child'])}",
        f"- Peak state directory size: {_mb(data['peak_state_bytes'])}",
    ]
    for item in data["repositories"]:
        lines += ["", f"## {item['repository']}", "", f"Status: **{item['status']}**"]
        if item["detail"]:
            lines += ["", _code(item["detail"])]
        if item.get("pull_request"):
            lines += ["", f"Pull request: {item['pull_request']}"]
        if "commit" not in item:
            continue
        read, skipped = item["files_read"], item["files_skipped"]
        lines += [
            "",
            f"Commit {_code(item['commit'])} on {_code(item['branch'])}. Read "
            f"{len(read)} files ({_mb(sum(f['bytes'] for f in read))}), "
            f"skipped {len(skipped)}. The JSON report lists every file.",
        ]
        for reason, count in sorted(Counter(s["reason"] for s in skipped).items()):
            names = [s["path"] for s in skipped if s["reason"] == reason]
            more = f" and {count - 20} more" if count > 20 else ""
            lines.append(f"- Skipped as {reason}: {', '.join(map(_code, names[:20]))}{more}")
        lines += ["", "### Instructions", ""]
        for found in item["instructions"]:
            where = _code(f"{found['path']}:{found['line']}")
            if found["action"] == "run":
                verb = "would run" if data["mode"] == "dry-run" else "allowed"
                lines.append(
                    f"- {where} {_code(found['command'])} {verb} on "
                    f"{len(found['target_files'])} files: "
                    f"{_code(found['attributes'].get('purpose', ''))}"
                )
                lines += [f"  - {_code(path)}" for path in found["target_files"][:50]]
            else:
                lines.append(f"- {where} {_code(found['command'])} not run: {found['reason']}")
        if not item["instructions"]:
            lines.append("None found.")
        if item.get("suggestion"):
            lines += [
                "",
                "To add a first instruction, put these lines in a Markdown file "
                "on the default branch, outside any code block:",
                "",
                "```text",
                item["suggestion"],
                "```",
            ]
        if outside := item["outside_instruction_globs"]:
            lines += ["", "### Ignored directives outside instruction_globs", ""]
            lines += [
                f"- {_code(f'''{o['path']}:{o['line']}''')} {_code(o['command'])}" for o in outside
            ]
        if item["problems"]:
            lines += ["", "### Problems", ""]
            lines += [
                f"- {_code(f'''{p['path']}:{p['line']}''')} {p['kind']} {_code(p['detail'])}"
                for p in item["problems"]
            ]
        if item.get("outcomes"):
            lines += ["", "### Outcomes", ""]
            lines += [
                f"- {_code(o['location'])} pass {o['pass']}: {o['result']} "
                f"{_code(o.get('detail') or ', '.join(o['files']) or '-')}"
                for o in item["outcomes"]
            ]
    return "\n".join(lines) + "\n"
