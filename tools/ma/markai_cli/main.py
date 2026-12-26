# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2025-2026 Epsilon Records
import logging
import sys  # <-- Added for detecting command-line arguments.
from pathlib import Path
from typing import Annotated

import typer
from markdown import Extension
from markdown.preprocessors import Preprocessor

from ma.core import parse_markai_file, process_instructions
from ma.parser import parse_document

app = typer.Typer()

# Configure logging
logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")


class InstructionNode:
    def __init__(self, command, attributes, data=None):
        self.command = command
        self.attributes = attributes
        self.data = data

    def __repr__(self):
        return f"InstructionNode(command={self.command}, attributes={self.attributes})"


class AttributeNode:
    def __init__(self, key, value):
        self.key = key
        self.value = value

    def __repr__(self):
        return f"AttributeNode(key={self.key}, value={self.value})"


class MarkAIPreprocessor(Preprocessor):
    """Adapt shared parser results to the existing Markdown node API."""

    def run(self, lines):
        # Markdown splits on LF before this hook. Match universal newline
        # handling in the file reader without expanding tabs in quoted values.
        if any("\r" in line for line in lines):
            source = "\n".join(lines).replace("\r\n", "\n").replace("\r", "\n")
            lines = source.split("\n")
        instructions, remaining = parse_document(lines)
        self.md.markai_instructions = [
            InstructionNode(
                item["command"],
                [AttributeNode(k, v) for k, v in item["attributes"].items()],
                item.get("data"),
            )
            for item in instructions
        ]
        return remaining


class MarkAIExtension(Extension):
    """
    A Python-Markdown extension to process MarkAI instructions.

    This extension scans the document for lines starting with '@ai:'
    and extracts them into structured instructions before rendering.
    """

    def extendMarkdown(self, md):
        md.registerExtension(self)
        preprocessor = MarkAIPreprocessor(md)
        # Parse quoted tabs before NormalizeWhitespace (priority 30) expands them.
        md.preprocessors.register(preprocessor, "markai_preprocessor", 31)


def makeExtension(**kwargs):
    return MarkAIExtension(**kwargs)


@app.command()
def process(
    file: Annotated[
        Path, typer.Argument(exists=True, readable=True, help="Path to the MarkAI file to process")
    ],
):
    """
    Process a MarkAI-enhanced Markdown file.
    """
    logging.info(f"Processing file: {file}")
    instructions = parse_markai_file(file)
    logging.info(f"Found {len(instructions)} MarkAI instructions.")
    process_instructions(instructions)


@app.command()
def version():
    """
    Display the version of the MarkAI tool.
    """
    typer.echo("MarkAI Reference Implementation v1.0")


# -------------------------------------------------------------------
# New: Interactive Prompt Mode Implementation
# -------------------------------------------------------------------
def interactive_prompt():
    """
    Interactive prompt mode for MarkAI.
    Type 'help' for available commands or 'exit' to quit.
    """
    print("Entering MarkAI prompt mode. Type 'help' for commands, or 'exit' to quit.")
    while True:
        try:
            command_input = input("ma> ").strip()
            if command_input.lower() in ("exit", "quit"):
                print("Exiting prompt mode.")
                break
            if command_input.lower() == "help":
                print(
                    "Available commands: /sync, /update_model, /format_json, /consciousness, "
                    "help, exit"
                )
                continue
            if command_input == "":
                continue
            # Construct a simple instruction dictionary from the input.
            instruction = {"command": command_input, "attributes": {}}
            # Execute the instruction via the core processing engine.
            process_instructions([instruction])
        except (KeyboardInterrupt, EOFError):
            print("\nExiting prompt mode.")
            break


# -------------------------------------------------------------------
# Modified main execution block: Enter interactive prompt mode if no arguments
# -------------------------------------------------------------------
if __name__ == "__main__":
    if len(sys.argv) == 1:
        interactive_prompt()
    else:
        app()
