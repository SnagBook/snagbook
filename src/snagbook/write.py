"""`new` and `renumber`: a number no visible branch holds; a move that a re-run finishes.

Everything that can refuse runs before the first write; the entry goes through the one write path
exclusively, so a parallel run never reads a half-written file and never takes the same number.
"""

from __future__ import annotations

import os
import re
import string
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date

from snagbook.grammar import EntryError, bare_list, field_line, holds_control, list_line
from snagbook.index import index_text, refuse_destruction, regenerate
from snagbook.project import (
    GitTimeout,
    Ledger,
    Project,
    Refusal,
    Unfinished,
    contained,
    entry_paths,
    entry_shape,
    git,
    load_entries,
    read_text,
    remove_within,
    write_within,
)
from snagbook.registers import Register, format_id, id_pattern, parse_entry
from snagbook.scan import files_naming

FETCH_TIMEOUT = 10
_FIXED = {"identifier", "today", "title"}


@dataclass(frozen=True)
class Filed:
    relative: str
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
    numbers = [int(found[1]) for found in map(entry_shape(ledger).fullmatch, names) if found]
    return max(numbers, default=0) + 1, "; ".join(filter(None, warnings)) or None


def _claim(
    project: Project, ledger: Ledger, number: int, render: Callable[[str, str], bytes]
) -> tuple[str, str]:
    """Write `render(identifier, relative)` under the first free number from `number`, through the
    one write path, exclusively; (identifier, relative) of what it took."""
    while True:
        identifier = format_id(ledger.register.prefix, number)
        relative = f"{ledger.directory}/{identifier}.md"
        try:
            write_within(project.root, relative, render(identifier, relative), exclusive=True)
            return identifier, relative
        except FileExistsError:
            number += 1


def flag(key: str) -> str:
    """The option `new` takes `key` by."""
    return f"--{key.replace('_', '-')}"


def _one_line(value: str, name: str) -> None:
    if holds_control(value):
        raise Refusal(f"{name} must be one line with no control characters")


def _one_item(item: str, key: str) -> None:
    """Refuse what a list would not read back as this one item: a list is written bare, so a
    comma makes two of it, and an empty one makes none."""
    _one_line(item, f"`{flag(key)}`")
    try:
        whole = bare_list(f"[{item}]", key, "") == (item,)
    except EntryError:
        whole = False
    if not whole:
        raise Refusal(f"`{flag(key)}` cannot hold {item!r}: a list holds each item bare")


def file_entry(  # noqa: PLR0913 - one argument per thing `new` is told
    project: Project,
    ledger: Ledger,
    title: str,
    values: Mapping[str, str],
    lists: Mapping[str, tuple[str, ...]],
    *,
    fetch: bool,
) -> Filed:
    """File a new entry and regenerate the index: `values` and `lists` hold every key
    `template_keys` names. Every refusal comes before the first write."""
    register = ledger.register
    _one_line(title, "the title")
    for key, value in values.items():
        _one_line(value, f"`{flag(key)}`")
    for key, items in lists.items():
        for item in items:
            _one_item(item, key)
    allowed = project.allowed_tags
    unknown = [tag for tag in lists["tags"] if allowed is not None and tag not in allowed]
    if unknown:
        raise Refusal(f"tag {unknown[0]!r} is not in `tags.allowed`")
    refuse_destruction(project, ledger)
    load_entries(project, ledger)
    lines = {key: field_line(key, value) for key, value in values.items()}
    lines.update((key, list_line(key, items)) for key, items in lists.items())
    extra = "".join(f"\n{key}:" for key in ledger.extra_keys)
    number, warning = allocate(project, ledger, fetch=fetch)

    def rendered(identifier: str, relative: str) -> bytes:
        text = register.template.format(
            identifier=identifier,
            title=field_line("title", title),
            today=date.today().isoformat(),
            **lines,
        )
        head, fence, body = text.partition("\n---\n")
        text = head + extra + fence + body
        parse_entry(text, relative, register, ledger.extra_keys)
        return text.encode("utf-8")

    _, relative = _claim(project, ledger, number, rendered)
    try:
        regenerate(project, ledger)
    except OSError as error:
        said = (
            f"filed {relative}, but {ledger.index} could not be written ({error.strerror}); run "
            f"`snagbook {register.name} index`, not `new` again, which would file it twice"
        )
        raise Unfinished(f"{said}; {warning}" if warning else said) from error
    return Filed(relative, warning)


def _word(identifier: str) -> re.Pattern[bytes]:
    """`identifier` as a word, on bytes, so line ends and non-UTF-8 text survive a rewrite."""
    return re.compile(rb"(?<![A-Za-z0-9_])" + re.escape(identifier.encode()) + rb"(?![A-Za-z0-9_])")


def _sweep(
    project: Project, ledger: Ledger, old: str, new: str, named: list[str]
) -> list[tuple[str, str]]:
    """`old` to `new` as a word, on bytes, in every file of `named` but `OLD.md`, told by
    identity: a filesystem that folds case spells one file two ways. (path, why) per file it
    could not rewrite."""
    unswept = []
    source = os.lstat(contained(project.root, f"{ledger.directory}/{old}.md"))
    word = _word(old)
    for name in named:
        try:
            path = contained(project.root, name)
            if os.path.samestat(os.lstat(path), source):
                continue
            write_within(project.root, name, word.sub(new.encode(), path.read_bytes()))
        except Refusal as error:
            unswept.append((name, str(error)))
        except OSError as error:
            unswept.append((name, error.strerror or type(error).__name__))
    return unswept


def _gone(project: Project, ledger: Ledger, old: str) -> Moved:
    """No `OLD.md`: a finished or never-started move, unless a file still mentions `old`. The
    index is not a mention: a run killed before its last write leaves it listing `old`."""
    mentioning = files_naming(project, ledger, old)[0]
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
        # Searched before the first write, so a search that fails refuses with nothing written;
        # `NEW.md` will hold no word `old`, so the search would not name it afterwards either.
        named, unread = files_naming(project, ledger, old)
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
            new, _ = _claim(project, ledger, number, lambda name, _: word.sub(name.encode(), data))
        unswept = (
            *(("git grep", line) for line in unread),
            *_sweep(project, ledger, old, new, named),
        )
        if not unswept:
            remove_within(project.root, source.path)
            regenerate(project, ledger, old)
    except OSError as error:
        raise Unfinished(
            f"{old} is not moved yet: a write failed ({error.strerror}); once it can be made, "
            f"run `snagbook {register.name} renumber {old}` again"
        ) from error
    return Moved(new, unswept, warning, folded=bool(twins))
