"""`touching` and `tagged`: read-only questions over the ledgers. What they find is repository-
authored text, handed on as data."""

from __future__ import annotations

from pathlib import Path, PurePosixPath

from snagbook.index import ranked
from snagbook.project import Ledger, Project, Refusal, load_entries
from snagbook.registers import REGISTERS, Entry


def _overlap(a: tuple[str, ...], b: tuple[str, ...]) -> bool:
    """Whether one path contains the other, by whole components: `src/a` is not in `src/ab`."""
    n = min(len(a), len(b))
    return n > 0 and a[:n] == b[:n]


def _parts_below_root(project: Project, argument: str, cwd: Path) -> tuple[str, ...]:
    try:
        return (cwd / argument).resolve().relative_to(project.root).parts
    except ValueError as error:
        raise Refusal(f"{argument!r} is outside the project root {project.root}") from error


def touching(project: Project, ledger: Ledger, paths: list[str], cwd: Path) -> list[Entry]:
    """Live entries whose `paths` overlap any of `paths`, read from `cwd`, in the index's order."""
    register = ledger.register
    asked = [_parts_below_root(project, path, cwd) for path in paths]
    found = [
        entry
        for entry in load_entries(project, ledger)
        if entry.status in register.live
        and any(
            _overlap(PurePosixPath(item).parts, parts)
            for item in entry.lists["paths"]
            for parts in asked
        )
    ]
    # The first section is the live one, whose order the index shows.
    return ranked(found, register.sections[0], register)


def tagged(project: Project, tags: tuple[str, ...]) -> list[Entry]:
    """Live entries of every register carrying any of `tags`: by level, high first, then prefix,
    then number. A register with no directory contributes nothing."""
    wanted = set(tags)
    rows: list[tuple[int, str, int, Entry]] = []
    for ledger in project.ledgers.values():
        register = ledger.register
        rank = register.vocabularies[register.level]
        rows.extend(
            (rank.index(entry.fields[register.level]), register.prefix, entry.number, entry)
            for entry in load_entries(project, ledger)
            if entry.status in register.live and wanted & set(entry.lists["tags"])
        )
    return [row[-1] for row in sorted(rows, key=lambda row: row[:-1])]


def tag_counts(project: Project) -> dict[str, dict[str, int]]:
    """Each tag in use, whatever its entries' status, with its count per register: the
    vocabulary a skill picks from."""
    counts: dict[str, dict[str, int]] = {}
    for name, ledger in project.ledgers.items():
        for entry in load_entries(project, ledger):
            for tag in entry.lists["tags"]:
                counts.setdefault(tag, dict.fromkeys(project.ledgers, 0))[name] += 1
    return dict(sorted(counts.items()))


def level(entry: Entry) -> str:
    """The value of the key its register ranks entries by; each register has its own such key."""
    return next(entry.fields[r.level] for r in REGISTERS.values() if r.level in entry.fields)
