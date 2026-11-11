"""The registers as data: an entry's keys and values, the index's sections, the `new` template.

A register is a value the engine is handed, not a subclass; `BR` and `TD` and their keys are fixed.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import PurePosixPath

from snagbook.grammar import EntryError, bare_list, iso_date, split, unquote

# The one definition of an identifier's digits: ASCII, three or more. `\d` would take any Unicode
# decimal digit, Arabic-Indic ones included.
DIGITS = "[0-9]{3,}"
ANY_ID = re.compile(rf"(?:BR|TD)-{DIGITS}")
TAG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
# What each list's items must look like; a list not named here holds free text.
_IDS = (ANY_ID, "an identifier")
_ITEMS = {"related": _IDS, "blocked_by": _IDS, "tags": (TAG, "a lower-case hyphenated tag")}
_FREE = (re.compile(r".+", re.DOTALL), "")

EVIDENCE_LABEL = "**What this evidence does not establish:**"
EVIDENCE_PLACEHOLDER = "the reading a later plan must not inherit"
# What `new` leaves on a body line a person still has to fill.
UNFILLED = "FILL:"


def id_pattern(prefix: str) -> re.Pattern[str]:
    """The identifiers of one prefix, the digits as group 1; use with `fullmatch`."""
    return re.compile(rf"{re.escape(prefix)}-({DIGITS})")


def format_id(prefix: str, number: int) -> str:
    return f"{prefix}-{number:03d}"


@dataclass(frozen=True)
class Section:
    """One index section, the entries of one status. `columns` is (heading, key) per column,
    `id` rendering as the link; `order` names the keys rows sort by before the id, each ranked
    by its vocabulary."""

    heading: str
    status: str
    columns: tuple[tuple[str, str], ...]
    order: tuple[str, ...] = ()


@dataclass(frozen=True)
class Register:
    name: str
    prefix: str
    title: str
    directory: str
    index: str
    keys: tuple[str, ...]  # in the order an entry writes them
    required: tuple[str, ...]
    required_unless_void: tuple[str, ...]
    statuses: tuple[str, ...]
    live: tuple[str, ...]
    void: str
    level: str  # the key that says how much an entry matters
    vocabularies: Mapping[str, tuple[str, ...]]  # closed sets of values, besides `statuses`
    dates: tuple[str, ...]
    lists: tuple[str, ...]
    sections: tuple[Section, ...]
    # `new` fills `{identifier}` and `{today}`; every other placeholder is its key's whole line.
    template: str
    body_labels: tuple[str, ...]
    evidence_label: str | None


@dataclass(frozen=True)
class Entry:
    """One parsed entry. `level` is the value of the key its register ranks entries by, `fields`
    each scalar key besides `id`, `title` and `status`, and `lists` each list, empty when the
    file leaves it out; `extra` holds each declared extra key, raw."""

    id: str
    title: str
    status: str
    level: str
    fields: Mapping[str, str]
    lists: Mapping[str, tuple[str, ...]]
    extra: Mapping[str, str]
    body: str
    path: str

    @property
    def number(self) -> int:
        return int(self.id.rsplit("-", 1)[1])


def _scalars(raw: dict[str, tuple[str, str]], register: Register, path: str) -> dict[str, str]:
    """Every scalar key's value, "" when absent, once each holds what its key allows."""
    values = {
        key: unquote(raw[key][1], key, raw[key][0]) if key in raw else ""
        for key in register.keys
        if key not in register.lists
    }
    for key in register.required:
        if not values[key].strip():
            raise EntryError(f"{path}: missing required frontmatter key `{key}`")
    identifier = values["id"]
    if not id_pattern(register.prefix).fullmatch(identifier):
        raise EntryError(f"{path}: `id` must look like {register.prefix}-nnn, got {identifier!r}")
    if PurePosixPath(path).name != f"{identifier}.md":
        raise EntryError(f"{path}: `id` is {identifier!r}, which is not the file's name")
    for key, allowed in {"status": register.statuses, **register.vocabularies}.items():
        # A bare empty key holds no value; a quoted empty one holds a value outside the set.
        if raw.get(key, ("", ""))[1] and values[key] not in allowed:
            got = values[key]
            raise EntryError(f"{path}: `{key}` must be one of {', '.join(allowed)}, got {got!r}")
    if values["status"] != register.void:
        for key in register.required_unless_void:
            if not values[key].strip():
                raise EntryError(f"{path}: missing required frontmatter key `{key}`")
    # Every date is required, so each has its line in `raw`.
    for key in register.dates:
        iso_date(values[key], key, raw[key][0])
    return values


def _lists(
    raw: dict[str, tuple[str, str]], register: Register, path: str
) -> dict[str, tuple[str, ...]]:
    lists: dict[str, tuple[str, ...]] = {}
    for key in register.lists:
        where, value = raw.get(key, (path, ""))
        lists[key] = bare_list(value, key, where)
        shape, shown = _ITEMS.get(key, _FREE)
        for item in lists[key]:
            if not shape.fullmatch(item):
                raise EntryError(f"{where}: `{key}` holds {item!r}, which is not {shown}")
    return lists


def parse_entry(
    text: str, path: str, register: Register, extra_keys: tuple[str, ...] = ()
) -> Entry:
    """Parse one entry's text, refusing anything ambiguous. `path` is root-relative and named in
    every message; it is never opened."""
    lines, body = split(text, path)
    raw: dict[str, tuple[str, str]] = {}
    extra = dict.fromkeys(extra_keys, "")
    for number, key, value in lines:
        if key in register.keys:
            raw[key] = (f"{path}:{number}", value)
        elif key in extra:
            extra[key] = value.strip(" \t")
        else:
            raise EntryError(f"{path}:{number}: unknown frontmatter key `{key}`")
    values = _scalars(raw, register, path)
    identifier = values.pop("id")
    return Entry(
        id=identifier,
        title=values.pop("title"),
        status=values.pop("status"),
        level=values[register.level],
        fields=values,
        lists=_lists(raw, register, path),
        extra=extra,
        body=body,
        path=path,
    )


_VOID = Section("Void identifiers", "void", (("ID", "id"), ("Why", "title")))
_LIVE = (
    ("ID", "id"),
    ("Sev", "severity"),
    ("Area", "area"),
    ("Title", "title"),
    ("Found", "found"),
)

_BUG_TEMPLATE = f"""---
id: {{identifier}}
{{title}}
status: open
{{severity}}
{{area}}
{{tags}}
found: {{today}}
{{source}}
fixed_in:
{{related}}
---

- **Found:** {{today}}
- **Where:** `path/to/file`, and the symbol or line in it

What goes wrong, what the user sees, and the evidence for it.

**Suggested fix:** what to change, and what must not change with it.

{EVIDENCE_LABEL} {EVIDENCE_PLACEHOLDER} —
name what the evidence is silent about, and what would have to be observed to settle it.
"""

BUGS = Register(
    name="bugs",
    prefix="BR",
    title="Bug reports",
    directory="docs/bugs",
    index="docs/bug-reports.md",
    keys=(
        "id",
        "title",
        "status",
        "severity",
        "area",
        "tags",
        "found",
        "source",
        "fixed_in",
        "related",
    ),
    required=("id", "title", "status", "found"),
    required_unless_void=("severity", "area"),
    statuses=("open", "partial", "fixed", "rejected", "void"),
    live=("open", "partial"),
    void="void",
    level="severity",
    vocabularies={"severity": ("high", "medium", "low")},
    dates=("found",),
    lists=("tags", "related"),
    sections=(
        Section("Open", "open", _LIVE),
        Section("Partially fixed", "partial", _LIVE),
        Section("Rejected", "rejected", _LIVE),
        Section("Fixed", "fixed", (("ID", "id"), ("Title", "title"), ("Fixed in", "fixed_in"))),
        _VOID,
    ),
    template=_BUG_TEMPLATE,
    body_labels=(),
    evidence_label=EVIDENCE_LABEL,
)

_DEBT_TEMPLATE = f"""---
id: {{identifier}}
{{title}}
status: open
{{category}}
{{area}}
{{tags}}
{{impact}}
{{size}}
{{gate}}
{{blocked_by}}
{{paths}}
found: {{today}}
{{source}}
closed_in:
{{related}}
---

- **Where:** {UNFILLED} …
- **Why it costs:** {UNFILLED} …
- **Done when:** {UNFILLED} …
"""
_CLOSED_DEBT = (("ID", "id"), ("Title", "title"), ("Closed in", "closed_in"))

DEBT = Register(
    name="debt",
    prefix="TD",
    title="Tech debt",
    directory="docs/debt",
    index="docs/tech-debt.md",
    keys=(
        "id",
        "title",
        "status",
        "category",
        "area",
        "tags",
        "impact",
        "size",
        "gate",
        "blocked_by",
        "paths",
        "found",
        "source",
        "closed_in",
        "related",
    ),
    required=("id", "title", "status", "found"),
    required_unless_void=("category", "area", "impact", "size", "gate"),
    statuses=("open", "done", "dropped", "void"),
    live=("open",),
    void="void",
    level="impact",
    vocabularies={"impact": ("high", "medium", "low"), "size": ("XS", "S", "M", "L", "XL")},
    dates=("found",),
    lists=("tags", "blocked_by", "paths", "related"),
    sections=(
        Section(
            "Open",
            "open",
            (
                ("ID", "id"),
                ("Impact", "impact"),
                ("Size", "size"),
                ("Gate", "gate"),
                ("Area", "area"),
                ("Title", "title"),
            ),
            order=("impact", "size"),
        ),
        Section("Done", "done", _CLOSED_DEBT),
        Section("Dropped", "dropped", _CLOSED_DEBT),
        _VOID,
    ),
    template=_DEBT_TEMPLATE,
    # As `new` writes them, the leading bullet included.
    body_labels=("- **Where:**", "- **Why it costs:**", "- **Done when:**"),
    evidence_label=None,
)

REGISTERS: dict[str, Register] = {"bugs": BUGS, "debt": DEBT}
