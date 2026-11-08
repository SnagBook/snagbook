"""Identifier mentions, found by git's own search from the project root: one call for `check` and
`renumber`. git lists the files, so ignored, deleted, linked and binary ones are skipped as git
skips them, and a subproject sees only itself, by its own paths."""

from __future__ import annotations

import re
import subprocess

from snagbook.project import Project, Refusal, git
from snagbook.registers import DIGITS, Register

FIXTURE_MARKER = "snagbook:fixtures"
# A user's config must not change the output's shape.
_CONFIG = ("-c", "grep.fullName=false", "-c", "grep.column=false", "-c", "color.ui=false")
# `-z -n -o`: path NUL line NUL match LF, one per match; a path may hold a newline, never a NUL.
_MATCH = re.compile(r"([^\0]*)\0([0-9]+)\0([^\n]*)\n")


def _grep(project: Project, *args: str) -> subprocess.CompletedProcess[str]:
    # `--no-color` too: `color.grep=always` wins over `color.ui=false`, and every match would then
    # fail the parse in silence.
    done = git(project.root, *_CONFIG, "grep", "--no-color", "--untracked", "-I", "-z", *args)
    # Exit 1 is no match; stderr naming a file git could not read is not a failure.
    if done.returncode not in (0, 1):
        raise Refusal(f"`git grep` failed with exit {done.returncode}: {done.stderr.strip()}")
    return done


def _names(done: subprocess.CompletedProcess[str]) -> list[str]:
    return [name for name in done.stdout.split("\0") if name]


def marked(project: Project) -> frozenset[str]:
    """Files holding the marker anywhere: sample data, exempt from the scan and the sweep."""
    return frozenset(_names(_grep(project, "-l", "-F", FIXTURE_MARKER)))


def mentions(
    project: Project, register: Register, *, skip: frozenset[str]
) -> dict[str, list[tuple[str, int]]]:
    """Each identifier of the register mentioned outside `skip`, with every (path, line)."""
    done = _grep(project, "-n", "-o", "-w", "-E", f"{register.prefix}-{DIGITS}")
    found: dict[str, list[tuple[str, int]]] = {}
    for path, line, identifier in _MATCH.findall(done.stdout):
        if path not in skip:
            found.setdefault(identifier, []).append((path, int(line)))
    return found


def files_naming(project: Project, identifier: str) -> tuple[list[str], list[str]]:
    """Every file naming `identifier` as a word, and git's stderr lines about what it could not
    read, which `renumber` names."""
    done = _grep(project, "-l", "-w", "-F", "-e", identifier)
    return _names(done), done.stderr.splitlines()
