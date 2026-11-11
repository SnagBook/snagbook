"""`check`: every rule over one register. It reports every finding it can and never writes; a bad
entry is one finding, not a stop. Which rules run is the register's and the project's data:
`evidence-boundary` where the register names an evidence label, `unfilled-body-line` where it
names body labels, `dead-path` over a `paths` list unless the project turned it off, and
`tag-vocabulary` where the project names its tags. With `--base`, `entry-removed` reads every
fork point with the base."""

from __future__ import annotations

import os
import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Literal, get_args

from snagbook import scan
from snagbook.grammar import EntryError, lf
from snagbook.index import foreign_lines, index_text, render_body, split_index
from snagbook.project import Ledger, Project, Refusal, contained, entry_shape, git, read_entries
from snagbook.registers import EVIDENCE_PLACEHOLDER, UNFILLED, Entry, Register

Rule = Literal[
    "unreadable-entry",
    "evidence-boundary",
    "foreign-index-content",
    "stale-index",
    "dangling-mention",
    "entry-removed",
    "unfilled-body-line",
    "dead-path",
    "tag-vocabulary",
]
ALL_RULES: tuple[Rule, ...] = get_args(Rule)
_HISTORY = "fetch the whole history (`fetch-depth: 0` in CI) and pass a base this clone holds"


@dataclass(frozen=True)
class Finding:
    rule: Rule
    path: str
    line: int | None
    message: str


def _unreadable(path: str, error: EntryError) -> Finding:
    """The error's own `path:line: ` prefix, when it has one, becomes the finding's place."""
    message = str(error)
    where = re.fullmatch(rf"{re.escape(path)}(?::([0-9]+))?: (.*)", message, re.DOTALL)
    if where is None:
        return Finding("unreadable-entry", path, None, message)
    line = int(where[1]) if where[1] else None
    return Finding("unreadable-entry", path, line, where[2])


def _filled(label: str, placeholder: str) -> re.Pattern[str]:
    """The label, same-line blanks only, then anything but the template's placeholder: the
    scaffold writes the label with its placeholder, which must not satisfy the rule it is for."""
    return re.compile(rf"^{re.escape(label)}[^\S\n]*(?!{re.escape(placeholder)})\S", re.MULTILINE)


def _unfilled_lines(entry: Entry, register: Register) -> Iterator[Finding]:
    missing = [
        label for label in register.body_labels if not _filled(label, UNFILLED).search(entry.body)
    ]
    if missing:
        needs = ", ".join(f"`{label}`" for label in missing)
        yield Finding("unfilled-body-line", entry.path, None, f"needs a filled line for {needs}")
    elif UNFILLED in entry.body:
        yield Finding("unfilled-body-line", entry.path, None, f"still holds `{UNFILLED}`")


def _dead_paths(project: Project, entry: Entry) -> Iterator[Finding]:
    """Each `paths` item that names nothing; one `contained` refuses names nothing it may reach."""
    for item in entry.lists.get("paths", ()):
        try:
            if os.path.lexists(contained(project.root, item)):
                continue
            why = "does not exist"
        except Refusal as error:
            why = str(error)
        yield Finding("dead-path", entry.path, None, f"`paths` names {item!r}: {why}")


def _entry_rules(project: Project, ledger: Ledger, entry: Entry) -> Iterator[Finding]:
    register = ledger.register
    label = register.evidence_label
    high = entry.level == "high"
    if label and high and not _filled(label, EVIDENCE_PLACEHOLDER).search(entry.body):
        message = f"`{register.level}` is high and needs a filled `{label}` line"
        yield Finding("evidence-boundary", entry.path, None, message)
    live = entry.status in register.live
    if live and register.body_labels:
        yield from _unfilled_lines(entry, register)
    if live and ledger.check_paths:
        yield from _dead_paths(project, entry)
    if project.allowed_tags is None:
        return
    tags = entry.lists["tags"]
    for tag in tags:
        if tag not in project.allowed_tags:
            message = f"tag {tag!r} is not in `tags.allowed`"
            yield Finding("tag-vocabulary", entry.path, None, message)
    if not tags and live:
        message = "a live entry carries no tag, and `tags.allowed` is set"
        yield Finding("tag-vocabulary", entry.path, None, message)


def _index_rules(
    text: str, ledger: Ledger, entries: list[Entry], present: set[str], unreadable: bool
) -> list[Finding]:
    header, body = split_index(text)
    foreign = set(foreign_lines(body, ledger, present))
    found = [
        Finding(
            "foreign-index-content",
            ledger.index,
            number,
            f"not written by snagbook, and `index` refuses to destroy it: {line!r}",
        )
        for number, line in enumerate(body.splitlines(), start=len(header.splitlines()) + 1)
        if line in foreign
    ]
    # Not while foreign content stands or an entry is unreadable: `index` would refuse, and
    # recommending it would hand over the destructive step.
    if not (found or unreadable) and (text or present) and lf(body) != render_body(entries, ledger):
        command = f"snagbook {ledger.register.name} index"
        message = f"does not match the entry files; run `{command}`"
        found.append(Finding("stale-index", ledger.index, None, message))
    return found


def _listed(project: Project, *args: str) -> list[str]:
    done = git(project.root, "--literal-pathspecs", "ls-tree", "-z", *args)
    if done.returncode != 0:
        raise Refusal(f"`git ls-tree` could not list a fork point: {done.stderr.strip()}")
    return [item for item in done.stdout.split("\0") if item]


def fork_entries(project: Project, ledger: Ledger, base: str) -> frozenset[str]:
    """Root-relative paths of the entry files directly in the ledger's directory at any fork
    point of HEAD with `base`. Unknown is refused, never read as no ledger."""
    if base.startswith("-"):
        raise Refusal(f"--base {base!r} is not a ref; {_HISTORY}")
    if git(project.root, "rev-parse", "--is-shallow-repository").stdout.strip() != "false":
        raise Refusal(f"this clone is shallow, so its fork points are unknown; {_HISTORY}")
    forks = git(project.root, "merge-base", "--all", base, "HEAD")
    if forks.returncode != 0:
        raise Refusal(
            f"--base {base!r} gives no fork point with HEAD: an unknown ref, unrelated "
            f"history, or no commits yet; {_HISTORY}"
        )
    parts = ledger.directory.split("/")
    name = entry_shape(ledger)
    found: set[str] = set()
    for fork in forks.stdout.split():
        # Through a symlink, `ls-tree -r` answers nothing and exit 0.
        for depth in range(1, len(parts) + 1):
            prefix = "/".join(parts[:depth])
            if any(item.startswith("120000 ") for item in _listed(project, fork, "--", prefix)):
                raise Refusal(
                    f"at the fork point {fork[:12]}, {prefix!r} is a symlink, so the ledger's "
                    "entries there cannot be listed"
                )
        listed = _listed(project, "-r", "--name-only", fork, "--", ledger.directory)
        found.update(path for path in listed if name.fullmatch(path))
    return frozenset(found)


def run_checks(project: Project, ledger: Ledger, base: str | None) -> list[Finding]:
    # The index first: a file is written before its row, so a row a parallel run adds has a file
    # by the time of the listing, and is never taken for a row with no entry.
    text = index_text(project, ledger)
    entries, errors = read_entries(project, ledger)
    paths = {entry.path for entry in entries} | {path for path, _ in errors}
    present = {PurePosixPath(path).stem for path in paths}
    findings = [_unreadable(path, error) for path, error in errors]
    for entry in entries:
        findings.extend(_entry_rules(project, ledger, entry))
    findings.extend(_index_rules(text, ledger, entries, present, bool(errors)))
    for identifier, places in scan.mentions(project, ledger).items():
        if identifier not in present:
            count = f"(referenced {len(places)} time(s))"
            message = f"mentions {identifier}, which has no entry file {count}"
            findings.append(Finding("dangling-mention", *min(places), message))
    if base is not None:
        # Compared with the listing by exact name: a rename in case alone is a removal.
        for path in sorted(fork_entries(project, ledger, base) - paths):
            message = f"is in the ledger at a fork point with {base!r} and gone from this tree"
            findings.append(Finding("entry-removed", path, None, message))
    return findings
