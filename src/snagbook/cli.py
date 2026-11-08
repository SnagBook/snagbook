"""The command line: argument parsing and exit codes."""

from __future__ import annotations

import argparse
from collections.abc import Sequence

from snagbook import __version__


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="snagbook")
    parser.add_argument("--version", action="version", version=f"snagbook {__version__}")
    try:
        parser.parse_args(argv)
        parser.error("a command is required")
    except SystemExit as stop:
        # argparse leaves through `SystemExit`, 0 for `--version` and 2 for a usage error;
        # the exit code is this function's return value, never an exception.
        return stop.code if isinstance(stop.code, int) else 2
