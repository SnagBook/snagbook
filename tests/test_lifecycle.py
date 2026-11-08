"""The ledger over its life: for each event in a repository's history, what each command does.

One test per cell of the matrix: an event down the side, a command across the top, in real
repositories. Where a cell names an accepted boundary, the test pins that boundary, so a change to
it is seen.

snagbook:fixtures: the identifiers below are sample data, not entries of any ledger.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path

import pytest
from conftest import Result, bug, git, write

from snagbook import project

Run = Callable[..., Result]

INDEX = "docs/bug-reports.md"
ENTRY = "docs/bugs/{}.md"
NEW = ("bugs", "new", "a later bug", "--severity", "low", "--area", "parser", "--no-fetch")
MOVED_CONFIG = '[bugs]\ndirectory = "docs/issues"\n'
TICKET_CONFIG = '[bugs]\nextra_keys = ["ticket"]\n'
TAGS_CONFIG = '[tags]\nallowed = ["food"]\n'


def commit(message: str = "a commit") -> None:
    git("add", "-A")
    git("commit", "-qm", message)


def ledger(root: Path, run: Run, *identifiers: str) -> None:
    """Entries as `bug()` writes them, each body its own, since entries differing only in `id:`
    are twins `renumber` folds; an index for them; a commit on `main`."""
    for number, identifier in enumerate(identifiers):
        write(root, ENTRY.format(identifier), bug(identifier, body=f"body {number}\n"))
    assert run("bugs", "index").code == 0
    commit("the ledger")


def index_bytes(root: Path) -> bytes:
    return (root / INDEX).read_bytes()


# No config, no ledger


def test_no_ledger_new_creates_it(repo: Path, run: Run) -> None:
    result = run(*NEW)
    assert result == Result(0, "docs/bugs/BR-001.md\n", "")
    assert (repo / "docs/bugs/BR-001.md").is_file()
    assert (repo / INDEX).is_file()
    assert not (repo / "snagbook.toml").exists()


def test_no_ledger_check_is_ok_and_still_judges_mentions(repo: Path, run: Run) -> None:
    assert run("bugs", "check") == Result(0, "bugs check: ok\n", "")
    write(repo, "notes.md", "see BR-009\n")
    result = run("bugs", "check")
    assert result.code == 1
    assert "notes.md:1: [dangling-mention]" in result.out
    assert not (repo / "docs").exists()


def test_no_ledger_check_base_is_ok(repo: Path, run: Run) -> None:
    git("commit", "-q", "--allow-empty", "-m", "first")
    assert run("bugs", "check", "--base", "main") == Result(0, "bugs check: ok\n", "")


def test_no_ledger_index_creates_the_index(repo: Path, run: Run) -> None:
    assert run("bugs", "index") == Result(0, f"{INDEX}: regenerated\n", "")
    assert index_bytes(repo).startswith(b"# Bug reports\n")
    assert b"## Open (0)\n" in index_bytes(repo)
    assert run("bugs", "check").code == 0


def test_no_ledger_renumber_has_nothing_to_move(repo: Path, run: Run) -> None:
    result = run("bugs", "renumber", "BR-001")
    assert result == Result(
        0, "BR-001 has no entry file and nothing mentions it: nothing to move\n", ""
    )
    assert not (repo / "docs").exists()


# `directory` moved with its files, in one commit


def move_the_directory(root: Path, run: Run) -> None:
    ledger(root, run, "BR-001", "BR-002")
    write(root, "notes.md", "see BR-001\n")
    commit("a note")
    git("switch", "-qc", "moved")
    git("mv", "docs/bugs", "docs/issues")
    write(root, "snagbook.toml", MOVED_CONFIG)


def test_moved_directory_new_continues_the_numbering(repo: Path, run: Run) -> None:
    move_the_directory(repo, run)
    result = run(*NEW)
    assert result == Result(0, "docs/issues/BR-003.md\n", "")
    assert b"](issues/BR-003.md)" in index_bytes(repo)


def test_moved_directory_check_finds_the_index_stale(repo: Path, run: Run) -> None:
    move_the_directory(repo, run)
    result = run("bugs", "check")
    assert result.code == 1
    assert f"{INDEX}: [stale-index]" in result.out
    assert "foreign-index-content" not in result.out


def test_moved_directory_check_base_passes_the_accepted_boundary(repo: Path, run: Run) -> None:
    move_the_directory(repo, run)
    assert run("bugs", "index").code == 0
    commit("the ledger moved")
    assert run("bugs", "check", "--base", "main") == Result(0, "bugs check: ok\n", "")


def test_moved_directory_index_rewrites_the_body(repo: Path, run: Run) -> None:
    move_the_directory(repo, run)
    assert run("bugs", "index") == Result(0, f"{INDEX}: regenerated\n", "")
    assert b"](issues/BR-001.md)" in index_bytes(repo)
    assert b"](bugs/BR-001.md)" not in index_bytes(repo)
    assert run("bugs", "check").code == 0


def test_moved_directory_renumber_works(repo: Path, run: Run) -> None:
    move_the_directory(repo, run)
    assert run("bugs", "renumber", "BR-001", "--no-fetch").code == 0
    assert (repo / "docs/issues/BR-003.md").is_file()
    assert not (repo / "docs/issues/BR-001.md").exists()
    assert (repo / "notes.md").read_text(encoding="utf-8") == "see BR-003\n"
    assert run("bugs", "check").code == 0


# `directory` changed, files not moved


def repoint_the_directory(root: Path, run: Run, *identifiers: str) -> None:
    ledger(root, run, *identifiers)
    write(root, "snagbook.toml", MOVED_CONFIG)


def test_repointed_directory_new_is_refused_by_the_rows(repo: Path, run: Run) -> None:
    repoint_the_directory(repo, run, "BR-001", "BR-002")
    before = index_bytes(repo)
    result = run(*NEW)
    assert result.code == 2
    assert "were not written by snagbook" in result.err
    assert not (repo / "docs/issues").exists()
    assert index_bytes(repo) == before


def test_repointed_directory_check_reports_mentions_and_foreign_rows(repo: Path, run: Run) -> None:
    repoint_the_directory(repo, run, "BR-001", "BR-002")
    result = run("bugs", "check")
    assert result.code == 1
    assert "[dangling-mention]" in result.out
    assert f"{INDEX}:" in result.out
    assert "[foreign-index-content]" in result.out


def test_repointed_directory_check_base_has_no_entry_removed(repo: Path, run: Run) -> None:
    repoint_the_directory(repo, run, "BR-001", "BR-002")
    result = run("bugs", "check", "--base", "main")
    assert result.code == 1
    assert "entry-removed" not in result.out
    assert "[dangling-mention]" in result.out


def test_repointed_directory_index_is_refused(repo: Path, run: Run) -> None:
    repoint_the_directory(repo, run, "BR-001", "BR-002")
    before = index_bytes(repo)
    result = run("bugs", "index")
    assert result.code == 2
    assert "were not written by snagbook" in result.err
    assert index_bytes(repo) == before


@pytest.mark.parametrize(
    ("entries", "said"),
    [
        (("BR-001", "BR-002"), "were not written by snagbook"),
        (("BR-001",), "still mentions BR-001"),
    ],
    ids=["the rows of other entries", "the entry's own mentions"],
)
def test_repointed_directory_renumber_is_refused(
    repo: Path, run: Run, entries: tuple[str, ...], said: str
) -> None:
    repoint_the_directory(repo, run, *entries)
    before = index_bytes(repo)
    result = run("bugs", "renumber", "BR-001", "--no-fetch")
    assert result.code == 2
    assert said in result.err
    assert index_bytes(repo) == before
    assert (repo / "docs/bugs/BR-001.md").is_file()


# `extra_keys` added, then removed


def test_extra_key_added_new_writes_a_bare_line(repo: Path, run: Run) -> None:
    write(repo, "snagbook.toml", TICKET_CONFIG)
    assert run(*NEW).code == 0
    text = (repo / "docs/bugs/BR-001.md").read_text(encoding="utf-8")
    assert "\nticket:\n---\n" in text
    assert run("bugs", "check").code == 0


def add_then_remove_the_key(root: Path, run: Run) -> None:
    write(root, "snagbook.toml", TICKET_CONFIG)
    assert run(*NEW).code == 0
    commit("an entry with the key")
    git("switch", "-qc", "removed")
    (root / "snagbook.toml").unlink()


def test_extra_key_removed_new_is_refused(repo: Path, run: Run) -> None:
    add_then_remove_the_key(repo, run)
    result = run(*NEW)
    assert result.code == 2
    assert "ticket" in result.err
    assert not (repo / "docs/bugs/BR-002.md").exists()


@pytest.mark.parametrize("base", [(), ("--base", "main")], ids=["check", "check --base"])
def test_extra_key_removed_check_reports_unreadable(
    repo: Path, run: Run, base: tuple[str, ...]
) -> None:
    add_then_remove_the_key(repo, run)
    result = run("bugs", "check", *base)
    assert result.code == 1
    assert "docs/bugs/BR-001.md:" in result.out
    assert "[unreadable-entry]" in result.out
    assert "ticket" in result.out


def test_extra_key_removed_index_is_refused(repo: Path, run: Run) -> None:
    add_then_remove_the_key(repo, run)
    before = index_bytes(repo)
    result = run("bugs", "index")
    assert result.code == 2
    assert "ticket" in result.err
    assert index_bytes(repo) == before


def test_extra_key_removed_renumber_is_refused(repo: Path, run: Run) -> None:
    add_then_remove_the_key(repo, run)
    result = run("bugs", "renumber", "BR-001", "--no-fetch")
    assert result.code == 2
    assert "ticket" in result.err
    assert (repo / "docs/bugs/BR-001.md").is_file()
    assert not (repo / "docs/bugs/BR-002.md").exists()


# `[tags] allowed` added over untagged entries


def allow_tags_over_entries(root: Path, run: Run) -> None:
    write(root, ENTRY.format("BR-003"), bug("BR-003", "fixed"))
    ledger(root, run, "BR-001", "BR-002")
    git("switch", "-qc", "tagged")
    write(root, "snagbook.toml", TAGS_CONFIG)


def test_tags_allowed_new_refuses_an_unknown_tag(repo: Path, run: Run) -> None:
    allow_tags_over_entries(repo, run)
    result = run(*NEW, "--tags", "drinks")
    assert result.code == 2
    assert "tag 'drinks' is not in `tags.allowed`" in result.err
    assert not (repo / "docs/bugs/BR-004.md").exists()
    assert run(*NEW, "--tags", "food").code == 0


@pytest.mark.parametrize("base", [(), ("--base", "main")], ids=["check", "check --base"])
def test_tags_allowed_check_reports_each_live_entry(
    repo: Path, run: Run, base: tuple[str, ...]
) -> None:
    allow_tags_over_entries(repo, run)
    result = run("bugs", "check", *base)
    assert result.code == 1
    reported = [line for line in result.out.splitlines() if "[tag-vocabulary]" in line]
    assert [line.split(":")[0] for line in reported] == [
        "docs/bugs/BR-001.md",
        "docs/bugs/BR-002.md",
    ]


def test_tags_allowed_index_is_unchanged(repo: Path, run: Run) -> None:
    allow_tags_over_entries(repo, run)
    before = index_bytes(repo)
    assert run("bugs", "index") == Result(0, f"{INDEX}: already current\n", "")
    assert index_bytes(repo) == before


def test_tags_allowed_renumber_is_unchanged(repo: Path, run: Run) -> None:
    allow_tags_over_entries(repo, run)
    assert run("bugs", "renumber", "BR-001", "--no-fetch") == Result(
        0, "BR-001 moved to BR-004\n", ""
    )
    assert (repo / "docs/bugs/BR-004.md").is_file()


# The ledger behind a symlink, now or at the fork


def behind_a_symlink(root: Path) -> None:
    write(root, "target/bugs/BR-001.md", bug("BR-001"))
    (root / "docs").symlink_to(root / "target", target_is_directory=True)
    commit("the ledger behind a symlink")


@pytest.mark.parametrize(
    "command",
    [
        NEW,
        ("bugs", "check"),
        ("bugs", "check", "--base", "main"),
        ("bugs", "index"),
        ("bugs", "renumber", "BR-001", "--no-fetch"),
    ],
    ids=["new", "check", "check --base", "index", "renumber"],
)
def test_ledger_behind_a_symlink_is_refused(repo: Path, run: Run, command: tuple[str, ...]) -> None:
    behind_a_symlink(repo)
    result = run(*command)
    assert result.code == 2
    assert "symlink at 'docs'" in result.err
    assert sorted(path.name for path in (repo / "target/bugs").iterdir()) == ["BR-001.md"]
    assert not (repo / "target/bug-reports.md").exists()


def test_ledger_behind_a_symlink_at_the_fork_refuses_check_base(repo: Path, run: Run) -> None:
    behind_a_symlink(repo)
    git("switch", "-qc", "real")
    git("rm", "-q", "docs")
    git("mv", "target", "docs")
    assert run("bugs", "index").code == 0
    commit("a real directory")
    assert run("bugs", "check").code == 0
    result = run("bugs", "check", "--base", "main")
    assert result.code == 2
    assert "'docs' is a symlink" in result.err


# A write fails part-way


def fail_replacing(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    """A real write up to the rename, which is refused for the file called `name`."""
    real = project._replace

    def refusing(temp: Path, target: Path) -> None:
        if target.name == name:
            raise PermissionError(13, "Permission denied", str(target))
        real(temp, target)

    monkeypatch.setattr(project, "_replace", refusing)


def test_failed_write_new_exits_1_and_says_to_run_index(
    repo: Path, run: Run, monkeypatch: pytest.MonkeyPatch
) -> None:
    with monkeypatch.context() as patch:
        fail_replacing(patch, "bug-reports.md")
        result = run(*NEW)
    assert result.code == 1
    assert "run `snagbook bugs index`, not `new` again" in result.err
    assert (repo / "docs/bugs/BR-001.md").is_file()
    assert run("bugs", "index").code == 0
    assert run("bugs", "check").code == 0


def test_failed_write_index_exits_2_and_leaves_the_file(
    repo: Path, run: Run, monkeypatch: pytest.MonkeyPatch
) -> None:
    ledger(repo, run, "BR-001")
    write(repo, ENTRY.format("BR-002"), bug("BR-002"))
    before = index_bytes(repo)
    fail_replacing(monkeypatch, "bug-reports.md")
    result = run("bugs", "index")
    assert result.code == 2
    assert index_bytes(repo) == before
    assert [path.name for path in (repo / "docs").iterdir() if path.name.endswith(".tmp")] == []


@pytest.mark.parametrize("failing", ["notes.md", "bug-reports.md"], ids=["sweep", "index"])
def test_failed_write_renumber_exits_1_and_the_same_command_finishes(
    repo: Path, run: Run, monkeypatch: pytest.MonkeyPatch, failing: str
) -> None:
    write(repo, "notes.md", "see BR-001\n")
    ledger(repo, run, "BR-001", "BR-002")
    command = ("bugs", "renumber", "BR-001", "--no-fetch")
    with monkeypatch.context() as patch:
        fail_replacing(patch, failing)
        result = run(*command)
    assert result.code == 1
    assert "run `snagbook bugs renumber BR-001` again" in result.err
    assert run(*command).code == 0
    assert not (repo / "docs/bugs/BR-001.md").exists()
    assert (repo / "docs/bugs/BR-003.md").is_file()
    assert (repo / "notes.md").read_text(encoding="utf-8") == "see BR-003\n"
    assert run("bugs", "check").code == 0


# Uninstalling the tool


def everything_under(top: Path) -> set[str]:
    return {
        os.path.relpath(os.path.join(folder, name), top).replace(os.sep, "/")
        for folder, dirs, files in os.walk(top)
        for name in (*dirs, *files)
    }


def test_uninstall_leaves_plain_files_and_no_state_anywhere_else(
    repo: Path, run: Run, tmp_path: Path
) -> None:
    git("commit", "-q", "--allow-empty", "-m", "first")
    git_config = (repo / ".git/config").read_bytes()
    before = everything_under(tmp_path)
    assert run(*NEW).code == 0
    assert run("bugs", "index").code == 0
    assert run("bugs", "check").code == 0
    added = everything_under(tmp_path) - before
    assert added == {
        "repo/docs",
        "repo/docs/bugs",
        "repo/docs/bugs/BR-001.md",
        "repo/docs/bug-reports.md",
    }
    assert (repo / ".git/config").read_bytes() == git_config
    assert list((tmp_path / "home").iterdir()) == []
    entry = (repo / "docs/bugs/BR-001.md").read_text(encoding="utf-8")
    assert entry.startswith("---\nid: BR-001\ntitle: a later bug\nstatus: open\n")
    assert "[BR-001](bugs/BR-001.md)" in (repo / INDEX).read_text(encoding="utf-8")
