"""`new` and `renumber`: a number no visible branch holds; a move that a re-run finishes.

Everything that can refuse runs before the first write; the entry goes through the one write path
exclusively, so a parallel run never reads a half-written file and never takes the same number.
"""

from __future__ import annotations

import os
import re
import string
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date

from snagbook.grammar import field_line, list_line
from snagbook.index import index_text, refuse_destruction, regenerate
from snagbook.project import (
    GitTimeout,
    Ledger,
    Project,
    Refusal,
    Unfinished,
    contained,
    entry_paths,
    git,
    load_entries,
    read_text,
    remove_within,
    write_within,
)
from snagbook.registers import DIGITS, Register, format_id, id_pattern, parse_entry
from snagbook.scan import files_naming, marked

FETCH_TIMEOUT = 10
_FIXED = {"identifier", "today", "title"}


@dataclass(frozen=True)
class Filed:
    relative: str
    identifier: str
    warning: str | None


@dataclass(frozen=True)
class Moved:
    """`new` is `None` when there was nothing to move; `folded` when a sibling already held the
    moved text, a twin or a killed run's `NEW.md`; `unswept` is (path, why) per file not
    rewritten, and while it is not empty `OLD.md` stays."""

    new: str | None
    unswept: tuple[tuple[str, str], ...]
    warning: str | None
    folded: bool = False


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


def _named(ledger: Ledger, number: int) -> tuple[str, str]:
    """An entry's identifier and its root-relative path."""
    identifier = format_id(ledger.register.prefix, number)
    return identifier, f"{ledger.directory}/{identifier}.md"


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
        identifier, relative = _named(ledger, number)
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


def _word(identifier: str) -> re.Pattern[bytes]:
    """`identifier` as a word, on bytes, so line ends and non-UTF-8 text survive a rewrite."""
    return re.compile(rb"(?<![A-Za-z0-9_])" + re.escape(identifier.encode()) + rb"(?![A-Za-z0-9_])")


def _sweep(project: Project, ledger: Ledger, old: str, new: str) -> tuple[tuple[str, str], ...]:
    """`old` to `new` as a word, on bytes, in every file git's search names, except marked files,
    the index, and `OLD.md`, told by identity: a filesystem that folds case spells one file two
    ways. `NEW.md` needs no skip: it holds no word `old`, so the search does not name it."""
    skip = marked(project) | {ledger.index}
    named, unread = files_naming(project, old)
    unswept = [("git grep", line) for line in unread]
    source = os.lstat(contained(project.root, f"{ledger.directory}/{old}.md"))
    word = _word(old)
    for name in named:
        if name in skip:
            continue
        try:
            path = contained(project.root, name)
            if os.path.samestat(os.lstat(path), source):
                continue
            write_within(project.root, name, word.sub(new.encode(), path.read_bytes()))
        except Refusal as error:
            unswept.append((name, str(error)))
        except OSError as error:
            unswept.append((name, error.strerror or type(error).__name__))
    return tuple(unswept)


def _gone(project: Project, ledger: Ledger, old: str) -> Moved:
    """No `OLD.md`: a finished or never-started move, unless a file still mentions `old`. The
    index is not a mention: a run killed before its last write leaves it listing `old`."""
    skip = marked(project) | {ledger.index}
    mentioning = [name for name in files_naming(project, old)[0] if name not in skip]
    if mentioning:
        raise Refusal(
            f"{ledger.directory}/{old}.md does not exist and {mentioning[0]} still mentions "
            f"{old}, so where it moved is unknown; `snagbook {ledger.register.name} check` "
            "lists the mentions"
        )
    if entry_paths(project, ledger) or index_text(project, ledger):
        regenerate(project, ledger, old)
    return Moved(None, (), None)


def renumber(project: Project, ledger: Ledger, old: str, *, fetch: bool) -> Moved:
    """Move `old` to a number no visible branch holds: write `NEW.md`, sweep, delete `OLD.md`,
    regenerate the index. What is on disk says how far a run got, so the same command finishes
    a killed one; no pointer is left at `old`."""
    register = ledger.register
    if not id_pattern(register.prefix).fullmatch(old):
        raise Refusal(f"{old!r} is not an identifier like {register.prefix}-nnn")
    refuse_destruction(project, ledger, old)
    entries = {entry.id: entry for entry in load_entries(project, ledger)}
    source = entries.get(old)
    if source is not None and source.status == register.void:
        raise Refusal(f"{old} is `{register.void}`: it holds nothing to move")
    try:
        if source is None:
            return _gone(project, ledger, old)
        data = read_text(project.root, source.path, raw=True).encode("utf-8")
        word = _word(old)
        twins = [
            entry.id
            for entry in entries.values()
            if entry.id != old
            and read_text(project.root, entry.path, raw=True).encode("utf-8")
            == word.sub(entry.id.encode(), data)
        ]
        warning = None
        if twins:
            new = twins[-1]
        else:
            number, warning = allocate(project, ledger, fetch=fetch)
            while True:
                new, relative = _named(ledger, number)
                moved = word.sub(new.encode(), data)
                try:
                    write_within(project.root, relative, moved, exclusive=True)
                    break
                except FileExistsError:
                    number += 1
        unswept = _sweep(project, ledger, old, new)
        if not unswept:
            remove_within(project.root, source.path)
            regenerate(project, ledger, old)
    except OSError as error:
        raise Unfinished(
            f"{old} is not moved yet: a write failed ({error.strerror}); once it can be made, "
            f"run `snagbook {register.name} renumber {old}` again"
        ) from error
    return Moved(new, unswept, warning, folded=bool(twins))
