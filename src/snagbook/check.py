"""`check`: every rule over one register. It reports every finding it can and never writes; a bad
entry is one finding, not a stop. Which rules run is the register's and the project's data:
`evidence-boundary` where the register names an evidence label, `tag-vocabulary` where the
project names its tags."""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import PurePosixPath

from snagbook import scan
from snagbook.grammar import EntryError
from snagbook.index import foreign_lines, index_text, render_body, split_index
from snagbook.project import Ledger, Project, entry_paths, read_entries
from snagbook.registers import EVIDENCE_PLACEHOLDER, Entry

ALL_RULES = (
    "unreadable-entry",
    "evidence-boundary",
    "foreign-index-content",
    "stale-index",
    "dangling-mention",
    "tag-vocabulary",
)


@dataclass(frozen=True)
class Finding:
    rule: str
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


def _filled(label: str) -> re.Pattern[str]:
    """The label, same-line blanks only, then anything but the template's placeholder: the
    scaffold writes the label with its placeholder, which must not satisfy the rule it is for."""
    placeholder = re.escape(EVIDENCE_PLACEHOLDER)
    return re.compile(rf"^{re.escape(label)}[^\S\n]*(?!{placeholder})\S", re.MULTILINE)


def _entry_rules(project: Project, ledger: Ledger, entry: Entry) -> Iterator[Finding]:
    register = ledger.register
    label = register.evidence_label
    high = entry.fields[register.level] == "high"
    if label and high and not _filled(label).search(entry.body):
        message = f"`{register.level}` is high and needs a filled `{label}` line"
        yield Finding("evidence-boundary", entry.path, None, message)
    if project.allowed_tags is None:
        return
    tags = entry.lists["tags"]
    for tag in tags:
        if tag not in project.allowed_tags:
            message = f"tag {tag!r} is not in `tags.allowed`"
            yield Finding("tag-vocabulary", entry.path, None, message)
    if not tags and entry.status in register.live:
        message = "a live entry carries no tag, and `tags.allowed` is set"
        yield Finding("tag-vocabulary", entry.path, None, message)


def _index_rules(
    project: Project, ledger: Ledger, entries: list[Entry], present: set[str], unreadable: bool
) -> list[Finding]:
    text = index_text(project, ledger)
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
    body = body.replace("\r\n", "\n").replace("\r", "\n")
    if not (found or unreadable) and (text or present) and body != render_body(entries, ledger):
        command = f"snagbook {ledger.register.name} index"
        message = f"does not match the entry files; run `{command}`"
        found.append(Finding("stale-index", ledger.index, None, message))
    return found


def run_checks(project: Project, ledger: Ledger, base: str | None) -> list[Finding]:
    paths = entry_paths(project, ledger)
    present = {PurePosixPath(path).stem for path in paths}
    entries, errors = read_entries(project, ledger)
    # `read_entries` keeps path order, so the paths that did not parse pair with its errors.
    parsed = {entry.path for entry in entries}
    failed = [path for path in paths if path not in parsed]
    findings = [_unreadable(path, error) for path, error in zip(failed, errors, strict=True)]
    for entry in entries:
        findings.extend(_entry_rules(project, ledger, entry))
    findings.extend(_index_rules(project, ledger, entries, present, bool(errors)))
    skip = scan.marked(project) | {ledger.index}
    for identifier, places in scan.mentions(project, ledger.register, skip=skip).items():
        if identifier not in present:
            message = f"{identifier} has no entry file {ledger.directory}/{identifier}.md"
            findings.extend(Finding("dangling-mention", *place, message) for place in places)
    return findings
