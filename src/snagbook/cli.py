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

from snagbook import __version__, check, index, query, write
from snagbook.grammar import EntryError
from snagbook.project import Project, Refusal, Unfinished, load_project
from snagbook.registers import REGISTERS, Entry, Register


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


Handler = Callable[[Project, argparse.Namespace], int]


def _index(project: Project, args: argparse.Namespace) -> int:
    ledger = project.ledgers[args.register]
    written = index.regenerate(project, ledger)
    emit(f"{ledger.index}: {'regenerated' if written else 'already current'}")
    return 0


def _check(project: Project, args: argparse.Namespace) -> int:
    ledger = project.ledgers[args.register]
    findings = check.run_checks(project, ledger, args.base)
    if not ledger.check_paths:
        emit("snagbook: `dead-path` is off: `check_paths = false`", stream=sys.stderr)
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


def _new(project: Project, args: argparse.Namespace) -> int:
    ledger = project.ledgers[args.register]
    scalars, listed = write.template_keys(ledger.register)
    values = {key: getattr(args, key) or "" for key in scalars}
    lists = {key: tuple(getattr(args, key) or ()) for key in listed}
    filed = write.file_entry(project, ledger, args.title, values, lists, fetch=not args.no_fetch)
    if filed.warning:
        emit(f"snagbook: warning: {filed.warning}", stream=sys.stderr)
    emit(filed.relative)
    return 0


def _renumber(project: Project, args: argparse.Namespace) -> int:
    ledger = project.ledgers[args.register]
    old = args.old
    moved = write.renumber(project, ledger, old, fetch=not args.no_fetch)
    if moved.warning:
        emit(f"snagbook: warning: {moved.warning}", stream=sys.stderr)
    if moved.unswept:
        files = ", ".join(f"{path} ({why})" for path, why in moved.unswept)
        raise Unfinished(
            f"{old} is not moved yet: {moved.new} is written, but the sweep could not rewrite "
            f"{files}, so {old}.md stays; once they can be written, run "
            f"`snagbook {ledger.register.name} renumber {old}` again"
        )
    if moved.new is None:
        emit(f"{old} has no entry file and nothing mentions it: nothing to move")
    elif moved.folded:
        emit(f"{old} folded into {moved.new}, which held its text but for `id:`")
    else:
        emit(f"{old} moved to {moved.new}")
    return 0


def _emit_entries(entries: list[Entry], *, as_json: bool) -> None:
    """One line per entry: id, level, area, title; `--json` rows add status, tags and path."""
    if as_json:
        rows = [
            {
                "id": entry.id,
                "level": entry.level,
                "area": entry.fields["area"],
                "title": entry.title,
                "status": entry.status,
                "tags": list(entry.lists["tags"]),
                "path": entry.path,
            }
            for entry in entries
        ]
        emit(json.dumps(rows))
    else:
        for entry in entries:
            emit(f"{entry.id}  {entry.level}  {entry.fields['area']}  {entry.title}")


def _touching(project: Project, args: argparse.Namespace) -> int:
    ledger = project.ledgers[args.register]
    entries = query.touching(project, ledger, args.paths)
    _emit_entries(entries, as_json=args.json)
    return 0


def _tagged(project: Project, args: argparse.Namespace) -> int:
    if args.tags:
        _emit_entries(query.tagged(project, tuple(args.tags)), as_json=args.json)
    else:
        counts = query.tag_counts(project)
        if args.json:
            emit(json.dumps(counts))
        else:
            for tag, per in counts.items():
                emit(f"{tag}  " + "  ".join(f"{name} {count}" for name, count in per.items()))
    return 0


def _add_new(commands: Any, register: Register) -> None:
    """`new`, its options read off the register: a key the template leaves a line for is an
    option, required where a live entry requires it, with the key's vocabulary as choices."""
    filer = commands.add_parser("new", help="file an entry under a number no visible branch holds")
    filer.add_argument("title")
    scalars, listed = write.template_keys(register)
    for key in scalars:
        required = key in register.required_unless_void
        choices = register.vocabularies.get(key)
        filer.add_argument(write.flag(key), required=required, choices=choices)
    for key in listed:
        # `extend`: `--paths=a --paths=b` is the spelling that takes an item starting with `-`.
        filer.add_argument(write.flag(key), nargs="+", action="extend", metavar=key.upper())
    filer.add_argument("--no-fetch", action="store_true", help="do not fetch origin first")
    filer.set_defaults(handler=_new)


def build_parser() -> argparse.ArgumentParser:
    parser = _Parser(prog="snagbook")
    parser.add_argument("--version", action="version", version=f"snagbook {__version__}")
    registers = parser.add_subparsers(dest="register", required=True)
    for name, register in REGISTERS.items():
        commands = registers.add_parser(name).add_subparsers(dest="command", required=True)
        _add_new(commands, register)
        mover = commands.add_parser("renumber", help="move an entry to a free number")
        mover.add_argument("old", metavar="OLD")
        mover.add_argument("--no-fetch", action="store_true", help="do not fetch origin first")
        mover.set_defaults(handler=_renumber)
        rebuild = commands.add_parser("index", help="rewrite the index body from the entry files")
        rebuild.set_defaults(handler=_index)
        checker = commands.add_parser("check", help="report what is wrong; never writes")
        checker.add_argument("--base", metavar="REF", help="also report entries removed since REF")
        checker.add_argument("--json", action="store_true", help="print the findings as JSON")
        checker.set_defaults(handler=_check)
        if "paths" in register.lists:
            toucher = commands.add_parser("touching", help="live debt naming any of these paths")
            toucher.add_argument("paths", nargs="+", metavar="PATH")
            toucher.add_argument("--json", action="store_true", help="print the entries as JSON")
            toucher.set_defaults(handler=_touching)
    tagger = registers.add_parser("tagged", help="live entries by tag, or the tags in use")
    tagger.add_argument("tags", nargs="*", metavar="TAG")
    tagger.add_argument("--json", action="store_true", help="print the result as JSON")
    tagger.set_defaults(handler=_tagged)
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
        return handler(project, args)
    except SystemExit as stop:
        # argparse leaves through `SystemExit`, 0 for `--help` and `--version`, 2 for a usage
        # error; the exit code is this function's return value, never an exception.
        return stop.code if isinstance(stop.code, int) else 2
    except Unfinished as error:
        emit(f"snagbook: {error}", stream=sys.stderr)
        return 1
    except (Refusal, EntryError, OSError) as error:
        # An `OSError` here is the machine's: a full disk, a read-only directory.
        emit(f"snagbook: {error}", stream=sys.stderr)
        return 2
    except Exception as error:
        emit(f"snagbook: internal error: {type(error).__name__}: {error}", stream=sys.stderr)
        return 2
