"""Identifier mentions, found by git's own search from the project root: one call for `check` and
`renumber`. git lists the files, so ignored, deleted, linked and binary ones are skipped as git
skips them. A project and one nested in it see only themselves, each by its own paths."""

from __future__ import annotations

import os
import re
import subprocess
from collections.abc import Callable
from functools import cache
from pathlib import PurePosixPath

from snagbook.project import CONFIG, Ledger, Project, Refusal, git
from snagbook.registers import DIGITS

FIXTURE_MARKER = "snagbook:fixtures"
# A user's config must not change the output's shape.
_CONFIG = ("-c", "grep.fullName=false", "-c", "grep.column=false")
# `-z -n -o`: path NUL line NUL match LF, one per match; a path may hold a newline, never a NUL.
_MATCH = re.compile(r"([^\0]*)\0([0-9]+)\0([^\n]*)\n")
_ROOT = PurePosixPath(".")


def _grep(project: Project, *args: str) -> subprocess.CompletedProcess[str]:
    # `--no-color`: `color.grep=always` would otherwise fail every match in the parse, in silence.
    done = git(project.root, *_CONFIG, "grep", "--no-color", "--untracked", "-I", "-z", *args)
    # Exit 1 is no match; stderr naming a file git could not read is not a failure.
    if done.returncode not in (0, 1):
        raise Refusal(f"`git grep` failed with exit {done.returncode}: {done.stderr.strip()}")
    return done


def _names(done: subprocess.CompletedProcess[str]) -> list[str]:
    return [name for name in done.stdout.split("\0") if name]


def marked(project: Project) -> frozenset[str]:
    """Files holding the marker anywhere: sample data."""
    return frozenset(_names(_grep(project, "-l", "-F", FIXTURE_MARKER)))


def _exempt(project: Project, ledger: Ledger) -> Callable[[str], bool]:
    """Whether a path is none of this ledger's to scan or sweep: a marked file, the index, or
    anything in a project of its own below this one, which numbers its entries itself."""
    skip = marked(project) | {ledger.index}

    @cache
    def nested(directory: PurePosixPath) -> bool:
        return directory != _ROOT and (
            os.path.lexists(project.root / directory / CONFIG) or nested(directory.parent)
        )

    return lambda path: path in skip or nested(PurePosixPath(path).parent)


def mentions(project: Project, ledger: Ledger) -> dict[str, list[tuple[str, int]]]:
    """Each identifier of the ledger's register that a file not exempt mentions, with every
    (path, line)."""
    exempt = _exempt(project, ledger)
    done = _grep(project, "-n", "-o", "-w", "-E", f"{ledger.register.prefix}-{DIGITS}")
    found: dict[str, list[tuple[str, int]]] = {}
    for path, line, identifier in _MATCH.findall(done.stdout):
        if not exempt(path):
            found.setdefault(identifier, []).append((path, int(line)))
    return found


def files_naming(project: Project, ledger: Ledger, identifier: str) -> tuple[list[str], list[str]]:
    """Every file not exempt that names `identifier` as a word, and git's stderr lines about
    what it could not read, which `renumber` names."""
    exempt = _exempt(project, ledger)
    done = _grep(project, "-l", "-w", "-F", "-e", identifier)
    return [name for name in _names(done) if not exempt(name)], done.stderr.splitlines()
