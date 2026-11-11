"""The index: a header the project owns, a body rendered from the entry files, the guard against
destroying a line only the index holds, and the merge conflict `index` repairs.

snagbook:fixtures: the identifiers below are sample data, not entries of any ledger.
"""

from __future__ import annotations

import os
import re
import shutil
from pathlib import Path
from types import ModuleType

import conftest
import pytest
from conftest import DEFAULT, HEADER, INDEX, Patch, Run, bug, commit, entry, git, refused, write

from snagbook import index as index_module
from snagbook import project as project_module
from snagbook.index import (
    foreign_lines,
    index_text,
    regenerate,
    render_body,
    render_header,
    split_index,
)
from snagbook.project import Ledger, Project, entry_paths, load_entries, load_project
from snagbook.registers import BUGS, DEBT

FIXTURES = Path(__file__).parent / "fixtures" / "index"
GOLDEN = Ledger(BUGS, "bugs", "bug-reports.md", (), True)
GOLDEN_DEBT = Ledger(DEBT, "debt", "tech-debt.md", (), True)
EMPTY_OPEN = "## Open (0)\n\n| ID | Sev | Area | Title | Found |\n|---|---|---|---|---|\n"


def rendered(root: Path) -> str:
    """The body the current entry files render to."""
    return render_body(load_entries(load_project(root), DEFAULT), DEFAULT)


def read(root: Path) -> bytes:
    return (root / INDEX).read_bytes()


@pytest.mark.parametrize("ledger", [GOLDEN, GOLDEN_DEBT], ids=["bugs", "debt"])
def test_the_body_matches_the_golden_file_byte_for_byte(ledger: Ledger) -> None:
    golden = (FIXTURES / ledger.index).read_bytes().decode("utf-8")
    entries = load_entries(Project(FIXTURES, {}, None), ledger)
    assert render_header(ledger) + render_body(entries, ledger) == golden
    assert split_index(golden) == (render_header(ledger), render_body(entries, ledger))


@pytest.mark.parametrize("ledger", [GOLDEN, GOLDEN_DEBT], ids=["bugs", "debt"])
def test_regenerating_the_golden_file_writes_nothing(repo: Path, ledger: Ledger) -> None:
    shutil.copytree(FIXTURES, repo, dirs_exist_ok=True)
    before = (repo / ledger.index).stat().st_mtime_ns
    assert regenerate(Project(repo, {}, None), ledger) is False
    assert (repo / ledger.index).stat().st_mtime_ns == before


@pytest.mark.parametrize(
    ("directory", "index", "link"),
    [
        ("docs/bugs", "docs/bug-reports.md", "bugs"),
        ("bugs", "bug-reports.md", "bugs"),
        ("docs/bugs", "docs/index/bugs.md", "../bugs"),
        ("docs/bugs", "docs/bugs/index.md", "."),
    ],
)
def test_links_are_relative_to_the_index(directory: str, index: str, link: str) -> None:
    ledger = Ledger(BUGS, directory, index, (), True)
    assert f"from `{link}/BR-*.md`;" in render_header(ledger)
    entries = load_entries(Project(FIXTURES, {}, None), GOLDEN)[:1]
    assert f"| [BR-001]({link}/BR-001.md) |" in render_body(entries, ledger)


@pytest.mark.parametrize(
    ("text", "header"),
    [
        ("# T\n\nprose only\n", "# T\n\nprose only\n"),
        ("# T", "# T"),
        ("## Open (1)\n", ""),
        ("# T\n### x\n\n## Open (1)\n", "# T\n### x\n\n"),
        ("# T\r\n\r\n## Open (1)\r\n", "# T\r\n\r\n"),
        ("# T\n\n<<<<<<< HEAD\n## Open (2)\n", "# T\n\n"),
        ("# T\n<<<<<<< HEAD\n\n## Open (2)\n", "# T\n<<<<<<< HEAD\n\n"),
        ("# T\n\n<<<<<<< HEAD\n<<<<<<< x\n## Open (2)\n", "# T\n\n<<<<<<< HEAD\n"),
    ],
)
def test_split_index(text: str, header: str) -> None:
    assert split_index(text) == (header, text[len(header) :])


@pytest.mark.parametrize(
    ("given", "header"),
    [("# Bugs, by hand", "# Bugs, by hand\n"), (EMPTY_OPEN, ""), ("", HEADER)],
    ids=["no-final-newline", "opens-with-a-section", "empty-index"],
)
def test_the_header_a_regeneration_writes(repo: Path, run: Run, given: str, header: str) -> None:
    entry(repo, "BR-001")
    write(repo, INDEX, given)
    assert run("bugs", "index").code == 0
    assert read(repo).decode() == header + rendered(repo)


def test_index_creates_the_index_with_the_projects_header(repo: Path, run: Run) -> None:
    assert index_text(load_project(), DEFAULT) == ""
    assert run("bugs", "index") == (0, f"{INDEX}: regenerated\n", "")
    assert read(repo).decode() == HEADER + rendered(repo)
    assert run("bugs", "index") == (0, f"{INDEX}: already current\n", "")


# Guard

FOREIGN = [
    "| [BR-009](bugs/BR-009.md) | low | parser | a row with no entry | 2026-01-02 |",
    "| a row naming no identifier |",
    "| a note | that names BR-001 in a later cell |",
    "\n## Notes\n\nkept by hand",
    "## Open  (1)",
    "## Open (one)",
    "Prose below a table.",
    "### x",
    "<<<<<<<",
]


@pytest.mark.parametrize("foreign", FOREIGN)
def test_a_line_the_renderer_does_not_write_is_refused(repo: Path, run: Run, foreign: str) -> None:
    entry(repo, "BR-001")
    run("bugs", "index")
    text = read(repo).decode().replace("|\n\n## Partially", f"|\n{foreign}\n\n## Partially")
    write(repo, INDEX, text)
    first = foreign.strip("\n").split("\n")[0]
    refused(run("bugs", "index"), f"the first being {first!r}")
    assert read(repo).decode() == text


def test_foreign_lines_judges_rows_by_entry_files_not_shape() -> None:
    row = "| [BR-001](bugs/BR-001.md) | low | parser | a | 2026-01-02 |"
    assert foreign_lines(row, DEFAULT, {"BR-001"}) == []
    assert foreign_lines(row, DEFAULT, {"BR-002"}) == [row]
    assert foreign_lines("| [TD-001](x/TD-001.md) |", DEFAULT, {"TD-001"}) != []


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("status: open", 'status: ""'),
        ("title: a title", 'title: ""'),
        ("title: a title\nstatus: open", "title: looks harmless\fstatus: fixed"),
        ("title: a title", 'title: " "'),
        ("area: parser", 'area: " "'),
    ],
    ids=[
        "quoted-empty-status",
        "quoted-empty-title",
        "form-feed-hides-a-key",
        "blank-title",
        "blank-area",
    ],
)
def test_an_entry_the_index_would_lose_stops_index_and_fails_check(
    repo: Path, run: Run, old: str, new: str
) -> None:
    write(repo, "docs/bugs/BR-001.md", bug("BR-001").replace(old, new))
    result = refused(run("bugs", "index"), "snagbook: docs/bugs/BR-001.md")
    assert not (repo / INDEX).exists()
    result = run("bugs", "check")
    assert result.code == 1
    assert "docs/bugs/BR-001.md" in result.out
    assert "[unreadable-entry]" in result.out


@pytest.mark.parametrize("target", [(index_module, "index", 0), (project_module, "check", 1)])
def test_a_row_another_run_adds_during_the_listing_is_not_foreign(
    repo: Path, run: Run, monkeypatch: Patch, target: tuple[ModuleType, str, int]
) -> None:
    module, command, code = target
    entry(repo, "BR-001")
    run("bugs", "index")

    def racing(project: Project, ledger: Ledger) -> list[str]:
        """The listing as it stood; only then does a parallel run file BR-002 and add its row."""
        monkeypatch.setattr(module, "entry_paths", entry_paths)
        listed = entry_paths(project, ledger)
        entry(repo, "BR-002")
        row = "| [BR-002](bugs/BR-002.md) | low | parser | a title | 2026-01-02 |\n"
        write(repo, INDEX, read(repo).decode().replace("\n## Partially", f"{row}\n## Partially", 1))
        return listed

    monkeypatch.setattr(module, "entry_paths", racing)
    result = run("bugs", command)
    assert result.code == code
    assert "foreign-index-content" not in result.out


def test_a_conflict_spanning_header_and_body_is_refused(repo: Path, run: Run) -> None:
    text = (
        "<<<<<<< HEAD\n# Bug reports\n\nOurs.\n\n"
        + EMPTY_OPEN
        + "=======\n# Bug reports\n\nTheirs.\n\n"
        + EMPTY_OPEN
        + ">>>>>>> other\n"
    )
    write(repo, INDEX, text)
    refused(run("bugs", "index"), "the first being '# Bug reports'")
    assert read(repo).decode() == text


def test_an_index_behind_a_symlink_is_refused(repo: Path, run: Run) -> None:
    write(repo, "elsewhere.md", HEADER)
    (repo / "docs").mkdir()
    (repo / INDEX).symlink_to(repo / "elsewhere.md")
    refused(run("bugs", "index"), "symlink")
    assert (repo / "elsewhere.md").read_text() == HEADER


def test_a_failed_index_write_exits_2_and_leaves_the_file(
    repo: Path, run: Run, monkeypatch: Patch
) -> None:
    write(repo, INDEX, HEADER + EMPTY_OPEN)
    entry(repo, "BR-001")

    def fail(*_: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", fail)
    assert run("bugs", "index") == (2, "", "snagbook: disk full\n")
    assert read(repo).decode() == HEADER + EMPTY_OPEN
    assert sorted(os.listdir(repo / "docs")) == ["bug-reports.md", "bugs"]


def test_a_crlf_index_that_is_current_is_not_written(repo: Path, run: Run) -> None:
    entry(repo, "BR-001")
    run("bugs", "index")
    crlf = read(repo).replace(b"\n", b"\r\n")
    (repo / INDEX).write_bytes(crlf)
    assert index_text(load_project(), DEFAULT) == crlf.decode()
    assert run("bugs", "index") == (0, f"{INDEX}: already current\n", "")
    assert read(repo) == crlf


def test_a_crlf_index_keeps_its_header_and_gets_an_lf_body(repo: Path, run: Run) -> None:
    write(repo, INDEX, (HEADER + EMPTY_OPEN).replace("\n", "\r\n"))
    entry(repo, "BR-001")
    assert run("bugs", "index").code == 0
    assert read(repo).decode() == HEADER.replace("\n", "\r\n") + rendered(repo)


@pytest.mark.parametrize("style", ["merge", "diff3", "zdiff3"])
@pytest.mark.parametrize(
    ("theirs", "opener_at_heading"),
    [(("BR-003",), False), (("BR-003", "BR-005"), True)],
    ids=["equal-counts", "unequal-counts"],
)
def test_an_index_conflict_is_repaired_by_index(
    repo: Path, run: Run, style: str, theirs: tuple[str, ...], opener_at_heading: bool
) -> None:
    def indexed_commit(message: str) -> None:
        assert run("bugs", "index").code == 0
        commit(message)

    entry(repo, "BR-001")
    indexed_commit("base")
    git("switch", "-q", "-c", "other")
    for identifier in theirs:
        entry(repo, identifier)
    indexed_commit("theirs")
    git("switch", "-q", "main")
    entry(repo, "BR-002")
    indexed_commit("ours")
    assert conftest.git_exit("-c", f"merge.conflictStyle={style}", "merge", "-q", "other") != 0
    text = read(repo).decode()
    assert "\n=======\n" in text
    assert ("\n||||||| " in text) is (style != "merge")
    assert bool(re.search(r"^<<<<<<< [^\n]*\n## Open", text, re.MULTILINE)) is opener_at_heading
    assert run("bugs", "index") == (0, f"{INDEX}: regenerated\n", "")
    assert read(repo).decode() == HEADER + rendered(repo)
    assert f"## Open ({2 + len(theirs)})" in rendered(repo)
