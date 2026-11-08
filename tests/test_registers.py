"""The bug register: its schema, its identifiers, and the entry reader over it.

snagbook:fixtures: the identifiers below are sample data, not entries of any ledger.
"""

from __future__ import annotations

import pytest

from snagbook.grammar import EntryError, field_line, list_line
from snagbook.registers import (
    ANY_ID,
    BUGS,
    DEBT,
    REGISTERS,
    Entry,
    format_id,
    id_pattern,
    parse_entry,
)

PATH = "docs/bugs/BR-001.md"
BASE = {
    "id": "BR-001",
    "title": "a title",
    "status": "open",
    "severity": "low",
    "area": "parser",
    "found": "2026-01-02",
}


BUGS_SCALARS = ("severity", "area", "found", "source", "fixed_in")


def text(fields: dict[str, str], body: str = "\nBody.\n") -> str:
    lines = "".join(f"{key}: {value}\n" if value else f"{key}:\n" for key, value in fields.items())
    return f"---\n{lines}---\n{body}"


def parse(fields: dict[str, str], extra_keys: tuple[str, ...] = ()) -> Entry:
    return parse_entry(text(fields), PATH, BUGS, extra_keys)


def test_every_field_is_read() -> None:
    fields = {
        **BASE,
        "tags": "[food, evals-2]",
        "source": "a review",
        "fixed_in": '"`abc1234`"',
        "related": "[BR-002, TD-010]",
    }
    entry = parse(fields)
    assert entry == Entry(
        id="BR-001",
        title="a title",
        status="open",
        fields={
            "severity": "low",
            "area": "parser",
            "found": "2026-01-02",
            "source": "a review",
            "fixed_in": "`abc1234`",
        },
        lists={"tags": ("food", "evals-2"), "related": ("BR-002", "TD-010")},
        extra={},
        body="Body.\n",  # one blank line after the block belongs to it
        path=PATH,
    )
    assert entry.number == 1


# The reader's quirks, each one a shape real ledgers hold.


def test_a_void_entry_needs_no_severity_area_source_or_fixed_in() -> None:
    entry = parse(
        {"id": "BR-001", "title": "never issued", "status": "void", "found": "2026-01-02"}
    )
    assert entry.status == "void"
    assert entry.fields == {**dict.fromkeys(BUGS_SCALARS, ""), "found": "2026-01-02"}
    assert entry.lists == {"tags": (), "related": ()}


@pytest.mark.parametrize("status", ["open", "rejected"])
def test_an_open_or_rejected_entry_may_leave_out_fixed_in_and_related(status: str) -> None:
    entry = parse({**BASE, "status": status})
    assert (entry.fields["fixed_in"], entry.lists["related"]) == ("", ())


@pytest.mark.parametrize(
    "fields",
    [
        dict(reversed(BASE.items())),
        {key: f'"{value}"' for key, value in BASE.items() if key != "area"},
    ],
    ids=["any-key-order", "mixed-quoting"],
)
def test_order_and_quoting_change_nothing(fields: dict[str, str]) -> None:
    assert parse({**BASE, **fields}) == parse(BASE)


def test_bare_related_and_fixed_in_are_empty() -> None:
    entry = parse({**BASE, "status": "fixed", "fixed_in": "", "related": "", "tags": ""})
    assert (entry.fields["fixed_in"], entry.lists["related"], entry.lists["tags"]) == ("", (), ())


def test_an_empty_list_is_empty() -> None:
    entry = parse({**BASE, "tags": "[]", "related": "[]"})
    assert entry.lists == {"tags": (), "related": ()}


@pytest.mark.parametrize("newline", ["\r\n", "\r"])
def test_crlf_and_cr_entries_read_as_lf_ones(newline: str) -> None:
    lf = parse_entry(text(BASE), PATH, BUGS)
    assert parse_entry(text(BASE).replace("\n", newline), PATH, BUGS) == lf


# Refusals: each names the file and the key.


@pytest.mark.parametrize(
    ("fields", "key"),
    [
        ({**BASE, "colour": "red"}, "colour"),
        ({**BASE, "regression": '["pytest"]'}, "regression"),
        ({**BASE, "status": "done"}, "status"),
        ({**BASE, "severity": "huge"}, "severity"),
        ({**BASE, "tags": "[Food]"}, "tags"),
        ({**BASE, "tags": "[food-]"}, "tags"),
        ({**BASE, "related": "[X-001]"}, "related"),
        ({**BASE, "related": "[BR-01]"}, "related"),
        ({**BASE, "related": "BR-002"}, "related"),
        ({**BASE, "id": "BR-002"}, "id"),
        ({**BASE, "id": "BR-1"}, "id"),
        ({**BASE, "title": "a\x1bb"}, "title"),
        ({**BASE, "title": "a\u202eb"}, "title"),
        ({**BASE, "found": "2026-02-30"}, "found"),
        ({**BASE, "found": '""'}, "found"),
        ({**BASE, "status": ""}, "status"),
        ({**BASE, "title": ""}, "title"),
        ({**BASE, "status": '""'}, "status"),
        ({**BASE, "title": '""'}, "title"),
        ({**BASE, "severity": '""', "status": "void"}, "severity"),
        ({key: value for key, value in BASE.items() if key != "found"}, "found"),
        ({key: value for key, value in BASE.items() if key != "title"}, "title"),
        ({key: value for key, value in BASE.items() if key != "severity"}, "severity"),
        ({key: value for key, value in BASE.items() if key != "area"}, "area"),
    ],
)
def test_a_broken_entry_is_refused_naming_the_key(fields: dict[str, str], key: str) -> None:
    with pytest.raises(EntryError, match=f"`{key}`") as raised:
        parse(fields)
    assert str(raised.value).startswith(PATH)


def test_a_bare_empty_key_stays_accepted_where_it_is_not_required() -> None:
    entry = parse({**BASE, "status": "void", "severity": "", "area": ""})
    assert (entry.fields["severity"], entry.fields["area"]) == ("", "")


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ("found: 2026-01-02\n", "found: 2026-01-02\narea: again\n", ":8: duplicate key `area`"),
        ("status: open\n", "status: open\n  sub: x\n", ":5: nested frontmatter"),
    ],
    ids=["duplicate-key", "nested-line"],
)
def test_a_line_the_grammar_cannot_read_is_refused(old: str, new: str, message: str) -> None:
    with pytest.raises(EntryError, match=f"{PATH}{message}"):
        parse_entry(text(BASE).replace(old, new), PATH, BUGS)


def test_arabic_indic_digits_are_not_an_identifier() -> None:
    digits = "\u0660\u0660\u0661"
    assert id_pattern("BR").fullmatch(f"BR-{digits}") is None
    assert ANY_ID.fullmatch(f"BR-{digits}") is None
    path = f"docs/bugs/BR-{digits}.md"
    with pytest.raises(EntryError, match="`id`"):
        parse_entry(text({**BASE, "id": f"BR-{digits}"}), path, BUGS)


def test_an_extra_key_is_kept_raw() -> None:
    entry = parse({**BASE, "ticket": "[none]"}, extra_keys=("ticket",))
    assert entry.extra == {"ticket": "[none]"}
    assert parse({**BASE, "ticket": "#12: x"}, extra_keys=("ticket",)).extra == {"ticket": "#12: x"}
    assert parse(BASE, extra_keys=("ticket",)).extra == {"ticket": ""}
    with pytest.raises(EntryError, match="unknown frontmatter key `ticket`"):
        parse({**BASE, "ticket": "[none]"})


def test_identifiers() -> None:
    assert format_id("BR", 7) == "BR-007"
    assert format_id("TD", 1234) == "TD-1234"
    assert id_pattern("BR").fullmatch("BR-1234")
    assert not id_pattern("BR").fullmatch("TD-123")
    assert ANY_ID.fullmatch("TD-001")
    assert not ANY_ID.fullmatch("XBR-001")


def test_the_bug_register_is_the_spec_table() -> None:
    assert REGISTERS == {"bugs": BUGS, "debt": DEBT}
    assert (BUGS.prefix, BUGS.directory, BUGS.index) == ("BR", "docs/bugs", "docs/bug-reports.md")
    assert " ".join(BUGS.keys) == "id title status severity area tags found source fixed_in related"
    assert BUGS.required == ("id", "title", "status", "found")
    assert BUGS.required_unless_void == ("severity", "area")
    assert BUGS.statuses == ("open", "partial", "fixed", "rejected", "void")
    assert BUGS.live == ("open", "partial")
    assert BUGS.vocabularies == {"severity": ("high", "medium", "low")}
    live = ("ID", "Sev", "Area", "Title", "Found")
    assert [(s.heading, s.statuses, tuple(h for h, _ in s.columns)) for s in BUGS.sections] == [
        ("Open", ("open",), live),
        ("Partially fixed", ("partial",), live),
        ("Rejected", ("rejected",), live),
        ("Fixed", ("fixed",), ("ID", "Title", "Fixed in")),
        ("Void identifiers", ("void",), ("ID", "Why")),
    ]


def test_the_template_parses_once_filled() -> None:
    filled = BUGS.template.format(
        identifier="BR-001",
        today="2026-01-02",
        title=field_line("title", 'a "quoted": title\\'),
        severity=field_line("severity", "high"),
        area=field_line("area", "parser"),
        tags=list_line("tags", ("food",)),
        source=field_line("source", "#12 in a review"),
        related=list_line("related", ("TD-002",)),
    )
    entry = parse_entry(filled, PATH, BUGS)
    assert (entry.title, entry.status, entry.fields["source"]) == (
        'a "quoted": title\\',
        "open",
        "#12 in a review",
    )
    assert entry.lists == {"tags": ("food",), "related": ("TD-002",)}
    assert f"{BUGS.evidence_label} " in entry.body


def test_the_debt_register_is_the_spec_table() -> None:
    assert (DEBT.prefix, DEBT.directory, DEBT.index) == ("TD", "docs/debt", "docs/tech-debt.md")
    assert " ".join(DEBT.keys) == (
        "id title status category area tags impact size gate blocked_by paths found source "
        "closed_in related"
    )
    assert DEBT.required_unless_void == ("category", "area", "impact", "size", "gate")
    assert (DEBT.statuses, DEBT.live) == (("open", "done", "dropped", "void"), ("open",))
    assert DEBT.vocabularies["size"] == ("XS", "S", "M", "L", "XL")


DEBT_HEAD = (
    "---\nid: TD-001\ntitle: t\nstatus: open\ncategory: c\narea: a\nimpact: low\nsize: S\n"
    "gate: g\nfound: 2026-01-02\n"
)


def parse_debt(size_and_more: str) -> Entry:
    text = DEBT_HEAD.replace("size: S", size_and_more) + "---\n"
    return parse_entry(text, "docs/debt/TD-001.md", DEBT)


def test_debt_lists_read_paths_and_name_either_register() -> None:
    lists = parse_debt("size: S\npaths: [a/b, c]\nblocked_by: []\nrelated: [BR-001]").lists
    assert (lists["paths"], lists["blocked_by"]) == (("a/b", "c"), ())
    assert lists["related"] == ("BR-001",)
    assert parse_debt("size: S\nblocked_by: [TD-002, BR-003]").lists["blocked_by"] == (
        "TD-002",
        "BR-003",
    )


def test_a_debt_size_outside_the_vocabulary_is_refused() -> None:
    with pytest.raises(EntryError, match="`size` must be one of XS, S, M, L, XL, got 'XXL'"):
        parse_debt("size: XXL")
