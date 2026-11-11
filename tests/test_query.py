"""`touching` and `tagged`: open debt by the paths it names, live entries of both registers by tag.

snagbook:fixtures: the identifiers below are sample data, not entries of any ledger.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from conftest import Result, Run, bug, debt, refused, write

import snagbook


def put(root: Path, *texts: str) -> None:
    """Each entry's text, in the register its `id` names."""
    for text in texts:
        identifier = text.split("\n")[1].removeprefix("id: ")
        register = "docs/bugs" if identifier.startswith("BR") else "docs/debt"
        write(root, f"{register}/{identifier}.md", text)


def ids(result: Result) -> list[str]:
    assert result.code == 0
    return [line.split()[0] for line in result.out.splitlines()]


@pytest.mark.parametrize(
    ("named", "argument", "matched"),
    [
        ("src/a", "src/a/b.py", True),
        ("src/a/b.py", "src/a", True),
        ("src/a", "src/a", True),
        ("src/a", "src/ab", False),
        ("src/ab", "src/a", False),
        ("src/a", ".", True),
    ],
)
def test_touching_overlaps_by_whole_components(
    repo: Path, run: Run, named: str, argument: str, matched: bool
) -> None:
    put(repo, debt("TD-001", paths=named))
    assert ids(run("debt", "touching", argument)) == (["TD-001"] if matched else [])


def test_touching_reads_a_relative_argument_from_the_working_directory(
    repo: Path, run: Run
) -> None:
    put(repo, debt("TD-001", paths="src/a.py"))
    (repo / "src").mkdir()
    os.chdir(repo / "src")
    assert ids(run("debt", "touching", "a.py")) == ["TD-001"]
    assert ids(run("debt", "touching", "../src/a.py")) == ["TD-001"]


def test_touching_refuses_a_path_outside_the_root_and_an_empty_one(repo: Path, run: Run) -> None:
    refused(run("debt", "touching", "../elsewhere.py"), "outside")
    refused(run("debt", "touching", ""), "'' names no path")


def test_touching_lists_live_debt_as_the_index_orders_it(repo: Path, run: Run) -> None:
    named = {"paths": "src"}
    put(
        repo,
        debt("TD-001", **named),
        debt("TD-002", impact="high", **named),
        debt("TD-003", "done", **named),
        debt("TD-004", "dropped", **named),
    )
    assert ids(run("debt", "touching", "src/a.py")) == ["TD-002", "TD-001"]
    assert ids(run("debt", "touching", "docs")) == []


def test_tagged_merges_the_registers_by_level_then_prefix_then_number(repo: Path, run: Run) -> None:
    put(
        repo,
        bug("BR-006", severity="high", tags="food"),
        bug("BR-001", "partial", severity="medium", tags="ui"),
        bug("BR-003", "fixed", severity="high", tags="food"),
        bug("BR-004", "void", tags="food"),
        debt("TD-002", impact="high", tags="food"),
        debt("TD-001", impact="low", tags="food"),
        debt("TD-003", "done", impact="high", tags="food"),
        debt("TD-004", "void", tags="food"),
    )
    assert ids(run("tagged", "food", "ui")) == ["BR-006", "TD-002", "BR-001", "TD-001"]
    assert ids(run("tagged", "ui")) == ["BR-001"]


JSON_ROW = (
    '[{"id": "TD-001", "level": "low", "area": "a", "title": "a debt", "status": "open", '
    '"tags": ["food"], "path": "docs/debt/TD-001.md"}]\n'
)


def test_one_line_per_entry_and_json_adds_status_tags_and_path(repo: Path, run: Run) -> None:
    put(repo, debt("TD-001", tags="food", paths="src"))
    assert run("tagged", "food").out == "TD-001  low  a  a debt\n"
    assert run("tagged", "food", "--json").out == JSON_ROW
    assert run("debt", "touching", "src", "--json").out == JSON_ROW


def test_tagged_with_no_arguments_counts_each_tag_per_register(repo: Path, run: Run) -> None:
    put(
        repo,
        bug("BR-001", tags="food, ui"),
        bug("BR-002", tags="food"),
        debt("TD-001", tags="food"),
    )
    assert run("tagged") == (0, "food  bugs 2  debt 1\nui  bugs 1  debt 0\n", "")
    counts = '{"food": {"bugs": 2, "debt": 1}, "ui": {"bugs": 1, "debt": 0}}\n'
    assert run("tagged", "--json").out == counts


def test_with_no_ledgers_at_all_tagged_finds_nothing_and_exits_0(repo: Path, run: Run) -> None:
    assert run("tagged") == (0, "", "")
    assert run("tagged", "food") == (0, "", "")
    assert run("tagged", "food", "--json") == (0, "[]\n", "")


def test_load_entries_exposes_an_extra_key_raw(repo: Path) -> None:
    write(repo, "snagbook.toml", '[debt]\nextra_keys = ["ticket"]\n')
    write(repo, "docs/debt/TD-001.md", debt("TD-001").replace("found:", "ticket: [none]\nfound:"))
    (entry,) = snagbook.load_entries("debt")
    assert entry.extra["ticket"] == "[none]"
