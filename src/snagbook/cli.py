"""The command line: argument parsing, exit codes, and the one writer to stdout and stderr."""

from __future__ import annotations

import argparse
import dataclasses
import io
import json
import sys
import unicodedata
from collections.abc import Callable, Sequence
from typing import Any, NoReturn, TextIO

from snagbook import __version__, check, index
from snagbook.grammar import EntryError
from snagbook.project import Ledger, Project, Refusal, Unfinished, load_project
from snagbook.registers import REGISTERS


def _escaped(character: str) -> str:
    if unicodedata.category(character) in ("Cc", "Cf"):
        return repr(character)[1:-1]
    return character


def emit(text: str, *, stream: TextIO | None = None) -> None:
    """Write `text` as one line, stdout by default. Every character in Unicode categories Cc and
    Cf is escaped, so a newline then `::error`, a CR, ESC, a C1 control or a bidi override in a
    repository's text reaches neither a terminal nor a CI log as itself: lines are structure this
    function adds, and a repository string never carries one."""
    (stream or sys.stdout).write("".join(map(_escaped, text)) + "\n")


class _Parser(argparse.ArgumentParser):
    """argparse, with every message it prints going through `emit`."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        # Python 3.14 colours help and usage, and `emit` would print the codes escaped.
        self.color = False

    def _print_message(self, message: str, file: Any = None) -> None:
        for line in message.rstrip("\n").split("\n"):
            emit(line, stream=file)

    def error(self, message: str) -> NoReturn:
        # One `emit`: the message may quote an argument holding a newline.
        self.print_usage(sys.stderr)
        emit(f"{self.prog}: error: {message}", stream=sys.stderr)
        raise SystemExit(2)


Handler = Callable[[Project, Ledger, argparse.Namespace], int]


def _index(project: Project, ledger: Ledger, args: argparse.Namespace) -> int:
    written = index.regenerate(project, ledger)
    emit(f"{ledger.index}: {'regenerated' if written else 'already current'}")
    return 0


def _check(project: Project, ledger: Ledger, args: argparse.Namespace) -> int:
    findings = check.run_checks(project, ledger, args.base)
    if args.json:
        listed = [dataclasses.asdict(finding) for finding in findings]
        emit(json.dumps({"ok": not findings, "findings": listed}))
    else:
        for finding in findings:
            line = "" if finding.line is None else f":{finding.line}"
            emit(f"{finding.path}{line}: [{finding.rule}] {finding.message}")
        summary = f"{len(findings)} finding(s)" if findings else "ok"
        emit(f"{ledger.register.name} check: {summary}")
    return 1 if findings else 0


def build_parser() -> argparse.ArgumentParser:
    parser = _Parser(prog="snagbook")
    parser.add_argument("--version", action="version", version=f"snagbook {__version__}")
    registers = parser.add_subparsers(dest="register", required=True)
    for name in REGISTERS:
        commands = registers.add_parser(name).add_subparsers(dest="command", required=True)
        rebuild = commands.add_parser("index", help="rewrite the index body from the entry files")
        rebuild.set_defaults(handler=_index)
        checker = commands.add_parser("check", help="report what is wrong; never writes")
        checker.add_argument("--base", metavar="REF", help="also report entries removed since REF")
        checker.add_argument("--json", action="store_true", help="print the findings as JSON")
        checker.set_defaults(handler=_check)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    # `—` in a title otherwise crashes a legacy console; a lone surrogate from a file name
    # prints as its escape.
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    try:
        args = build_parser().parse_args(argv)
        project = load_project()
        handler: Handler = args.handler
        return handler(project, project.ledgers[args.register], args)
    except SystemExit as stop:
        # argparse leaves through `SystemExit`, 0 for `--help` and `--version`, 2 for a usage
        # error; the exit code is this function's return value, never an exception.
        return stop.code if isinstance(stop.code, int) else 2
    except Unfinished as error:
        emit(f"snagbook: {error}", stream=sys.stderr)
        return 1
    except (Refusal, EntryError) as error:
        emit(f"snagbook: {error}", stream=sys.stderr)
        return 2
    except Exception as error:
        emit(f"snagbook: internal error: {type(error).__name__}: {error}", stream=sys.stderr)
        return 2
