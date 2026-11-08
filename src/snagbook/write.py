"""`new` and `renumber`: a number no visible branch holds; a move that a re-run finishes.

Everything that can refuse runs before the first write; the entry goes through the one write path
exclusively, so a parallel run never reads a half-written file and never takes the same number.
"""

from __future__ import annotations

import re
import string
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date

from snagbook.grammar import field_line, list_line
from snagbook.index import refuse_destruction, regenerate
from snagbook.project import (
    GitTimeout,
    Ledger,
    Project,
    Refusal,
    Unfinished,
    entry_paths,
    git,
    load_entries,
    write_within,
)
from snagbook.registers import DIGITS, Register, format_id, parse_entry

FETCH_TIMEOUT = 10
_FIXED = {"identifier", "today", "title"}


@dataclass(frozen=True)
class Filed:
    relative: str
    identifier: str
    warning: str | None


def template_keys(register: Register) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """(scalar keys, list keys) the register's template leaves a whole line for, in its order:
    what `new` takes as options."""
    named = [name for _, name, _, _ in string.Formatter().parse(register.template) if name]
    keys = [name for name in named if name not in _FIXED]
    return (
        tuple(key for key in keys if key not in register.lists),
        tuple(key for key in keys if key in register.lists),
    )


def _fetch(project: Project) -> str | None:
    """Best effort and bounded; a skipped fetch says which way it failed. No `origin`: silent."""
    if git(project.root, "remote", "get-url", "origin").returncode != 0:
        return None
    try:
        done = git(
            project.root,
            *("fetch", "--quiet", "--no-recurse-submodules", "origin"),
            timeout=FETCH_TIMEOUT,
        )
    except GitTimeout:
        how = f"timed out after {FETCH_TIMEOUT:g} s"
    else:
        if done.returncode == 0:
            return None
        how = "failed"
    return f"`git fetch origin` {how}, so numbers on origin's branches were not counted"


def allocate(project: Project, ledger: Ledger, *, fetch: bool) -> tuple[int, str | None]:
    """1 + the maximum over entry file names in the directory and every file added under it on
    any ref, with the warning to print, if any. Names, not `id:` lines: a name is what a write
    would collide with."""
    warnings = [_fetch(project)] if fetch else []
    names = list(entry_paths(project, ledger))
    try:
        log = git(
            project.root,
            *("-c", "log.showRoot=true", "--literal-pathspecs", "log", "--all", "--no-renames"),
            *("-m", "--relative", "--diff-filter=A", "--format=", "--name-only", "-z"),
            *("--", f"{ledger.directory}/"),
        )
        failed = log.returncode != 0
    except GitTimeout:
        failed = True
    if failed:
        warnings.append(
            "the history could not be read, so entries on other refs were not counted; the "
            "number comes from the directory alone"
        )
    else:
        names.extend(log.stdout.split("\0"))
    prefix = ledger.register.prefix
    shape = re.compile(rf"{re.escape(ledger.directory)}/{prefix}-({DIGITS})\.md")
    numbers = [int(found[1]) for found in map(shape.fullmatch, names) if found]
    return max(numbers, default=0) + 1, "; ".join(filter(None, warnings)) or None


def _one_line(value: str, name: str) -> None:
    # A line separator splits a frontmatter line as a newline does.
    if any(unicodedata.category(char) in ("Cc", "Cf", "Zl", "Zp") for char in value):
        raise Refusal(f"{name} must be one line with no control characters")


def file_entry(  # noqa: PLR0913 - the interface Task 8 and the CLI share
    project: Project,
    ledger: Ledger,
    title: str,
    values: Mapping[str, str],
    lists: Mapping[str, tuple[str, ...]],
    *,
    fetch: bool,
) -> Filed:
    """File a new entry and regenerate the index. Every refusal comes before the first write."""
    register = ledger.register
    _one_line(title, "the title")
    for key, value in values.items():
        _one_line(value, f"`--{key.replace('_', '-')}`")
    for key, items in lists.items():
        for item in items:
            _one_line(item, f"`--{key.replace('_', '-')}`")
    allowed = project.allowed_tags
    unknown = [tag for tag in lists.get("tags", ()) if allowed is not None and tag not in allowed]
    if unknown:
        raise Refusal(f"tag {unknown[0]!r} is not in `tags.allowed`")
    refuse_destruction(project, ledger)
    load_entries(project, ledger)
    scalars, listed = template_keys(register)
    lines = {key: field_line(key, values.get(key, "")) for key in scalars}
    lines.update((key, list_line(key, tuple(lists.get(key, ())))) for key in listed)
    extra = "".join(f"\n{key}:" for key in ledger.extra_keys)
    number, warning = allocate(project, ledger, fetch=fetch)
    while True:
        identifier = format_id(register.prefix, number)
        relative = f"{ledger.directory}/{identifier}.md"
        text = register.template.format(
            identifier=identifier,
            title=field_line("title", title),
            today=date.today().isoformat(),
            **lines,
        )
        head, fence, body = text.partition("\n---\n")
        text = head + extra + fence + body
        parse_entry(text, relative, register, ledger.extra_keys)
        try:
            write_within(project.root, relative, text.encode("utf-8"), exclusive=True)
            break
        except FileExistsError:
            number += 1
    try:
        regenerate(project, ledger)
    except OSError as error:
        said = (
            f"filed {relative}, but {ledger.index} could not be written ({error.strerror}); run "
            f"`snagbook {register.name} index`, not `new` again, which would file it twice"
        )
        raise Unfinished(f"{said}; {warning}" if warning else said) from error
    return Filed(relative, identifier, warning)
