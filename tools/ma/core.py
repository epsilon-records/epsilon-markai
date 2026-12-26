# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
import logging
from datetime import datetime
from pathlib import Path

from ma.parser import (
    parse_document,
    parse_instruction_line,  # noqa: F401 - callers import it from here.
)
from ma.plugins import PluginManager

plugin_manager = PluginManager()  # Global instance for plugin management


def parse_markai_file(file_path: Path):
    """Parse a complete document before offering any instructions for execution."""
    try:
        with file_path.open(encoding="utf-8") as source:
            instructions, _ = parse_document(source)
            return instructions
    except (OSError, UnicodeError) as error:
        logging.error("Error reading %s: %s", file_path, error)
        return []


def execute_instruction(instr: dict):
    """
    Execute a single MarkAI instruction based on the provided command and attributes.
    """
    command = instr.get("command", "")
    attributes = instr.get("attributes", {})
    logging.info(f"Executing command '{command}' with attributes {attributes}")

    if command == "/sync":
        # Write the current timestamp to .markai/LAST_SYNC.txt
        last_sync_dir = Path(".markai")
        last_sync_dir.mkdir(exist_ok=True)
        last_sync_file = last_sync_dir / "LAST_SYNC.txt"
        timestamp = datetime.now().isoformat()
        last_sync_file.write_text(f"Last sync: {timestamp}\n", encoding="utf-8")
        logging.info(f"Sync performed at {timestamp}")
    elif command == "/update_model":
        if attributes.get("locked", attributes.get("lock")) == "true":
            logging.info("Executing locked update model command (immutable).")
        else:
            logging.info("Updating model.")
    elif command == "/format_json":
        logging.info("Formatting JSON as per instruction.")
    elif command == "/consciousness":
        logging.info("Executing preemptive consciousness command.")
    elif command == "include":
        included_file = attributes.get("include", "")
        logging.info(f"Including external file: {included_file}")
        # Here you might process the included file.
    else:
        logging.info(f"Unrecognized command '{command}'. No action taken.")


def process_instructions(instructions: list):
    """
    Process a list of instructions, ensuring that preemptive commands execute first,
    and allowing plugin hooks to run before, during, and after instruction processing.
    """
    # Execute pre-processing hooks to allow plugins to modify the instructions.
    instructions = plugin_manager.execute_pre_process(instructions)

    # Separate preempt and normal instructions.
    preempt_instructions = []
    normal_instructions = []
    for instr in instructions:
        attrs = instr.get("attributes", {})
        if attrs.get("preempt", attrs.get("prio")) == "true":
            preempt_instructions.append(instr)
        else:
            normal_instructions.append(instr)

    for instr in preempt_instructions:
        # Allow plugins to hook into each instruction.
        plugin_manager.execute_on_instruction(instr)
        try:
            execute_instruction(instr)
        except Exception as e:
            logging.error(f"Error executing preempt command {instr.get('command')}: {e}")

    for instr in normal_instructions:
        plugin_manager.execute_on_instruction(instr)
        try:
            execute_instruction(instr)
        except Exception as e:
            logging.error(f"Error executing command {instr.get('command')}: {e}")

    # Execute post-processing hooks after instructions are processed.
    plugin_manager.execute_post_process(instructions)
