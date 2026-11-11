"""The flat frontmatter subset: what the reader accepts, what it refuses, and the writer's pair.

snagbook:fixtures: the identifiers below are sample data, not entries of any ledger.
"""

from __future__ import annotations

import pytest

from snagbook.grammar import (
    EntryError,
    bare_list,
    field_line,
    iso_date,
    list_line,
    split,
    unquote,
)

# YAML's indicator set, less `"`: a value starting with `"` is the quoted form.
INDICATORS = "-?:,[]{}#&*!|>'%@`"


@pytest.mark.parametrize(
    "value",
    ["plain", "a: b", "# x", "ends:", "`abc1234`", 'say "hi"', "back\\slash", "# trailing\\"],
)
def test_field_line_round_trips_through_the_reader(value: str) -> None:
    # `# trailing\` is the case for the backslash-run parity: a quoted value ending in `\\` is
    # closed, and testing the last two characters instead refuses the writer's own output.
    lines, body = split(f"---\n{field_line('title', value)}\n---\n", "e.md")
    [(number, key, raw)] = lines
    assert (number, key, body) == (2, "title", "")
    assert unquote(raw, key, "e.md") == value


@pytest.mark.parametrize("indicator", INDICATORS)
def test_a_bare_value_leading_with_an_indicator_is_refused(indicator: str) -> None:
    with pytest.raises(EntryError, match="`source` needs double quotes"):
        unquote(f"{indicator}412 in the tracker", "source", "e.md")
    assert field_line("source", f"{indicator}412").startswith('source: "')


@pytest.mark.parametrize("raw", ["a: b", "key #1", "ends:"])
def test_a_bare_value_a_yaml_reader_would_split_is_refused(raw: str) -> None:
    with pytest.raises(EntryError, match="needs double quotes"):
        unquote(raw, "source", "e.md")


def test_only_two_escapes_exist() -> None:
    assert unquote('"a \\"b\\" \\\\ c"', "title", "e.md") == 'a "b" \\ c'
    with pytest.raises(EntryError, match="unsupported escape"):
        unquote('"a\\nb"', "title", "e.md")


def test_a_quote_the_quotes_do_not_escape_is_refused() -> None:
    # A YAML reader ends the scalar at it and fails on what follows.
    with pytest.raises(EntryError, match='`title` holds a `"` its quotes do not escape'):
        unquote('"say "hi" now"', "title", "e.md")


@pytest.mark.parametrize("raw", ['"abc', '"abc\\"', '"'])
def test_an_unterminated_quote_is_refused(raw: str) -> None:
    with pytest.raises(EntryError, match="`title` has an unterminated quoted value"):
        unquote(raw, "title", "e.md")


@pytest.mark.parametrize("raw", ["a\x1bb", '"a\x00b"', "a\tb", "a\u202eb", '"a\u200bb"'])
def test_a_scalar_with_a_control_or_format_character_is_refused(raw: str) -> None:
    with pytest.raises(EntryError, match="`title` holds a control or format character"):
        unquote(raw, "title", "e.md")


def test_a_plain_scalar_is_stripped() -> None:
    assert unquote("  spaced \u00a0", "title", "e.md") == "spaced"


@pytest.mark.parametrize(
    "text",
    [
        "---\r\nid: BR-001\r\ntitle: x\r\n---\r\n\r\nbody\r\n",
        "---\rid: BR-001\rtitle: x\r---\r\rbody\r",
        "---\nid: BR-001\ntitle: x\n---\n\nbody\n",
    ],
)
def test_crlf_and_lone_cr_frontmatter_read(text: str) -> None:
    lines, body = split(text, "e.md")
    assert lines == [(2, "id", "BR-001"), (3, "title", "x")]
    assert body.rstrip("\r\n") == "body"


def test_a_crlf_fence_is_not_read_as_two_breaks() -> None:
    # Read as `\r` then `\n`, `---` CRLF `---` CRLF would close a block it never opened.
    with pytest.raises(EntryError, match="no `---` frontmatter"):
        split("---\r\n---\r\nbody\r\n", "e.md")


SEPARATORS = {
    "FF": "\f",
    "VT": "\v",
    "FS": "\x1c",
    "GS": "\x1d",
    "RS": "\x1e",
    "NEL": "\x85",
    "LS": "\u2028",
    "PS": "\u2029",
}


@pytest.mark.parametrize("separator", SEPARATORS.values(), ids=SEPARATORS.keys())
def test_only_lf_ends_a_line_and_any_other_separator_is_refused_in_the_value(
    separator: str,
) -> None:
    lines, _ = split(f"---\ntitle: a{separator}status: fixed\n---\n", "e.md")
    assert lines == [(2, "title", f"a{separator}status: fixed")]
    with pytest.raises(EntryError, match="`title` holds a control or format character"):
        unquote(lines[0][2], "title", "e.md")


def test_blank_frontmatter_lines_are_skipped_and_the_value_keeps_its_text() -> None:
    lines, _ = split("---\nid:   BR-001  \n\nfixed_in:\n---\n", "e.md")
    assert lines == [(2, "id", "BR-001  "), (4, "fixed_in", "")]


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("no frontmatter\n", "e.md: no `---` frontmatter"),
        ("---\nid: x\n---", "e.md: no `---` frontmatter"),
        ("---\nid: x\n  nested: y\n---\n", "e.md:3: nested frontmatter"),
        ("---\nid: x\n\tnested: y\n---\n", "e.md:3: nested frontmatter"),
        ("---\nid: x\nbogus line\n---\n", "e.md:3: expected `key: value`"),
        ("---\nid: x\nArea: y\n---\n", "e.md:3: expected `key: value`"),
        ("---\nid: x\narea:y\n---\n", "e.md:3: expected `key: value`"),
        ("---\nid: x\nid: y\n---\n", "e.md:3: duplicate key `id`"),
    ],
)
def test_split_refuses_what_is_not_flat_key_value(text: str, message: str) -> None:
    with pytest.raises(EntryError, match=message):
        split(text, "e.md")


@pytest.mark.parametrize("value", ["2026-02-30", "20260230", "2026-W33-1", "2026-1-01", ""])
def test_iso_date_refuses_what_is_not_a_real_extended_date(value: str) -> None:
    with pytest.raises(EntryError, match="`found`"):
        iso_date(value, "found", "e.md")


def test_iso_date_accepts_a_real_day() -> None:
    iso_date("2024-02-29", "found", "e.md")


@pytest.mark.parametrize(
    ("raw", "items"),
    [
        ("", ()),
        ("[]", ()),
        ("[ ]", ()),
        ("[a]", ("a",)),
        ("[a, b]", ("a", "b")),
        ("[a,b ]", ("a", "b")),
    ],
)
def test_bare_list_reads_unquoted_items(raw: str, items: tuple[str, ...]) -> None:
    assert bare_list(raw, "tags", "e.md") == items


@pytest.mark.parametrize("raw", ["a, b", "[a, b", "a]", '["a"'])
def test_bare_list_refuses_what_is_not_an_inline_list(raw: str) -> None:
    with pytest.raises(EntryError, match="`tags` must be an inline list"):
        bare_list(raw, "tags", "e.md")


@pytest.mark.parametrize("item", ["x #y", "*.py", "app/[id]/page.tsx", "a{b}", "a: b", '"a"'])
def test_bare_list_refuses_an_item_a_yaml_reader_would_not_take_for_a_string(item: str) -> None:
    with pytest.raises(EntryError, match="which a list cannot hold bare"):
        bare_list(f"[ok, {item}]", "paths", "e.md")


def test_bare_list_refuses_an_item_with_a_control_character() -> None:
    with pytest.raises(EntryError, match="`paths` holds a control or format character"):
        bare_list("[a\x1b[2J]", "paths", "e.md")


def test_the_writer_escapes_quotes_and_backslashes_inside_quotes() -> None:
    # A YAML reader ends the scalar at a bare `"`; this reader would not notice.
    assert field_line("title", '# say "hi" \\') == 'title: "# say \\"hi\\" \\\\"'


def test_writers_leave_no_trailing_space() -> None:
    assert field_line("source", "") == "source:"
    assert field_line("source", "a review") == "source: a review"
    assert list_line("tags", ()) == "tags:"
    assert list_line("tags", ("food", "evals")) == "tags: [food, evals]"
