"""`renumber OLD`: write `NEW`, sweep, delete `OLD`, the index; what is on disk says how far a run
got, so the same command finishes a killed one. No pointer is left at the old number.

snagbook:fixtures: the identifiers below are sample data, not entries of any ledger.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import conftest
import pytest
from conftest import INDEX, Patch, Run, bug, commit, debt, entry, git, refused, tree, write

from snagbook import cli, index, project
from snagbook import write as writer
from snagbook.project import Refusal, load_entries, load_project


def related(root: Path, identifier: str, *named: str) -> None:
    text = bug(identifier).replace("found:", f"related: [{', '.join(named)}]\nfound:")
    write(root, f"docs/bugs/{identifier}.md", text)


def ids(root: Path) -> dict[str, str]:
    loaded = load_project(root)
    return {item.id: item.status for item in load_entries(loaded, loaded.ledgers["bugs"])}


def indexed(run: Run) -> None:
    assert run("bugs", "index").code == 0
    commit("ledger")


def test_a_move_rewrites_mentions_and_leaves_the_rest(repo: Path, run: Run) -> None:
    entry(repo, "BR-001", body="The moved entry's own prose names BR-001.\n")
    related(repo, "BR-002", "BR-001")
    write(repo, "src/code.py", "# fixes BR-001\n")
    write(repo, "docs/notes.md", "BR-001, not BR-0010 nor XBR-001 nor BR-001x.\n")
    write(repo, "tests/sample.md", "snagbook:fixtures\nBR-001 is sample data\n")
    (repo / "image.bin").write_bytes(b"\x00\x01BR-001\x00")
    indexed(run)
    result = run("bugs", "renumber", "BR-001")
    assert result == (0, "BR-001 moved to BR-003\n", "")
    assert (repo / "src/code.py").read_text() == "# fixes BR-003\n"
    assert (repo / "docs/notes.md").read_text() == "BR-003, not BR-0010 nor XBR-001 nor BR-001x.\n"
    assert "related: [BR-003]\n" in (repo / "docs/bugs/BR-002.md").read_text()
    moved = (repo / "docs/bugs/BR-003.md").read_text()
    assert moved == bug("BR-003", body="The moved entry's own prose names BR-003.\n")
    assert (repo / "tests/sample.md").read_text() == "snagbook:fixtures\nBR-001 is sample data\n"
    assert (repo / "image.bin").read_bytes() == b"\x00\x01BR-001\x00"
    assert not (repo / "docs/bugs/BR-001.md").exists()
    assert ids(repo) == {"BR-002": "open", "BR-003": "open"}
    assert "BR-001" not in (repo / INDEX).read_text()


def test_check_is_clean_after_a_move_and_new_passes_history(repo: Path, run: Run) -> None:
    entry(repo, "BR-001")
    related(repo, "BR-002", "BR-001")
    write(repo, "notes.md", "See BR-001.\n")
    indexed(run)
    git("switch", "-qc", "other")
    entry(repo, "BR-005")
    commit("filed elsewhere")
    git("switch", "-q", "main")
    assert run("bugs", "renumber", "BR-001").out == "BR-001 moved to BR-006\n"
    assert run("bugs", "check") == (0, "bugs check: ok\n", "")


def test_a_crlf_file_stays_crlf_and_changes_one_line(repo: Path, run: Run) -> None:
    entry(repo, "BR-001")
    write(repo, "notes.txt", "one\r\nsee BR-001\r\nthree\r\n")
    indexed(run)
    assert run("bugs", "renumber", "BR-001").code == 0
    assert (repo / "notes.txt").read_bytes() == b"one\r\nsee BR-002\r\nthree\r\n"
    assert git("diff", "--numstat", "--", "notes.txt") == "1\t1\tnotes.txt\n"


def test_a_crlf_entry_moves_byte_for_byte(repo: Path, run: Run) -> None:
    text = bug("BR-001").replace("\n", "\r\n")
    write(repo, "docs/bugs/BR-001.md", text)
    indexed(run)
    assert run("bugs", "renumber", "BR-001").code == 0
    assert (repo / "docs/bugs/BR-002.md").read_bytes() == text.replace("BR-001", "BR-002").encode()


@conftest.POSIX_ONLY
def test_an_executable_keeps_its_mode(repo: Path, run: Run) -> None:
    entry(repo, "BR-001")
    script = write(repo, "run.sh", "#!/bin/sh\necho BR-001\n")
    script.chmod(0o755)
    indexed(run)
    assert run("bugs", "renumber", "BR-001").code == 0
    assert script.read_text() == "#!/bin/sh\necho BR-002\n"
    assert script.stat().st_mode & 0o777 == 0o755


@pytest.mark.parametrize("status", ["open", "partial", "fixed", "rejected"])
def test_every_status_but_void_moves_and_keeps_it(repo: Path, run: Run, status: str) -> None:
    entry(repo, "BR-001", status)
    indexed(run)
    assert run("bugs", "renumber", "BR-001").code == 0
    assert ids(repo) == {"BR-002": status}
    assert run("bugs", "check").code == 0


OWN = {"docs/bugs/BR-001.md": bug("BR-001")}
VOID = {"docs/bugs/BR-001.md": bug("BR-001", "void").replace("a title", "never issued")}
BROKEN = {**OWN, "docs/bugs/BR-002.md": "no frontmatter\n"}
HAND_NOTES = {**OWN, INDEX: "# Bugs\n\n## Open (1)\n\nhand-written notes\n"}
MENTIONED = {"docs/bugs/BR-002.md": bug("BR-002"), "notes.md": "BR-001 went somewhere\n"}


@pytest.mark.parametrize(
    ("files", "old", "said"),
    [
        (OWN, "BR-01", "'BR-01' is not an identifier like BR-nnn"),
        (VOID, "BR-001", "BR-001 is `void`: it holds nothing to move"),
        (BROKEN, "BR-001", "docs/bugs/BR-002.md: no `---` frontmatter"),
        (HAND_NOTES, "BR-001", "'hand-written notes'"),
        (MENTIONED, "BR-001", "notes.md still mentions BR-001"),
    ],
    ids=["malformed", "void", "unparsable-sibling", "foreign-index", "missing-but-mentioned"],
)
def test_refused_with_nothing_written(
    repo: Path, run: Run, files: dict[str, str], old: str, said: str
) -> None:
    for path, text in files.items():
        write(repo, path, text)
    before = tree(repo)
    refused(run("bugs", "renumber", old), said)
    assert tree(repo) == before


@pytest.mark.parametrize("marked", [False, True], ids=["empty", "marked-file-is-no-mention"])
def test_nothing_to_move_exits_0(repo: Path, run: Run, marked: bool) -> None:
    files = {"sample.md": b"snagbook:fixtures\nBR-001 is sample data\n"} if marked else {}
    for path, data in files.items():
        (repo / path).write_bytes(data)
    moved = "BR-001 has no entry file and nothing mentions it: nothing to move\n"
    assert run("bugs", "renumber", "BR-001") == (0, moved, "")
    assert tree(repo) == files


def test_a_debt_move_sweeps_a_bug_entry_that_names_it(repo: Path, run: Run) -> None:
    write(repo, "docs/debt/TD-001.md", debt("TD-001"))
    related(repo, "BR-001", "TD-001")
    assert run("debt", "index").code == 0
    assert run("bugs", "index").code == 0
    assert run("debt", "renumber", "TD-001").out == "TD-001 moved to TD-002\n"
    assert "related: [TD-002]\n" in (repo / "docs/bugs/BR-001.md").read_text()
    assert run("debt", "check").code == 0


def test_a_re_run_after_success_writes_nothing(repo: Path, run: Run) -> None:
    entry(repo, "BR-001")
    write(repo, "notes.md", "BR-001\n")
    indexed(run)
    assert run("bugs", "renumber", "BR-001").code == 0
    after = tree(repo)
    again = run("bugs", "renumber", "BR-001")
    assert again.code == 0
    assert "nothing to move" in again.out
    assert tree(repo) == after


def test_a_body_naming_its_own_number_moves_with_it(repo: Path, run: Run) -> None:
    entry(repo, "BR-001", body="BR-001 repeats, and BR-001 again.\n")
    indexed(run)
    assert run("bugs", "renumber", "BR-001").out == "BR-001 moved to BR-002\n"
    moved = (repo / "docs/bugs/BR-002.md").read_text()
    assert moved == bug("BR-002", body="BR-002 repeats, and BR-002 again.\n")
    assert run("bugs", "check") == (0, "bugs check: ok\n", "")
    after = tree(repo)
    again = run("bugs", "renumber", "BR-001")
    assert again.code == 0
    assert "nothing to move" in again.out
    assert tree(repo) == after


class Killed(BaseException):
    """A kill: not an `Exception`, so `main` does not turn it into an exit code."""


def scenario(root: Path) -> None:
    """A ledger whose move makes every kind of write: `NEW`, three sweeps, the delete, the
    index."""
    root.mkdir()
    subprocess.run(["git", "init", "-q", "--initial-branch=main", str(root)], check=True)
    os.chdir(root)
    entry(root, "BR-001", body="Prose naming BR-001.\n")
    related(root, "BR-002", "BR-001")
    write(root, "notes.md", "BR-001\n")
    write(root, "src/code.py", "# BR-001\n")
    loaded = load_project(root)
    index.regenerate(loaded, loaded.ledgers["bugs"])
    commit("ledger")


def test_every_kill_point_is_finished_by_the_same_command(
    tmp_path: Path, repo: Path, monkeypatch: Patch, capsys: pytest.CaptureFixture[str]
) -> None:
    calls: list[str] = []
    kill_at = [0]
    real_write, real_remove = project.write_within, project.remove_within

    def counted(relative: str) -> None:
        calls.append(relative)
        if len(calls) == kill_at[0]:
            raise Killed

    def writing(root: Path, relative: str, data: bytes, *, exclusive: bool = False) -> None:
        counted(relative)
        real_write(root, relative, data, exclusive=exclusive)

    def removing(root: Path, relative: str) -> None:
        counted(relative)
        real_remove(root, relative)

    for module in (writer, index):
        monkeypatch.setattr(module, "write_within", writing)
    monkeypatch.setattr(writer, "remove_within", removing)
    command = ["bugs", "renumber", "BR-001"]

    scenario(tmp_path / "whole")
    calls.clear()
    assert cli.main(command) == 0
    expected = tree(tmp_path / "whole")
    points = list(calls)
    assert points == [
        "docs/bugs/BR-003.md",
        "docs/bugs/BR-002.md",
        "notes.md",
        "src/code.py",
        "docs/bugs/BR-001.md",
        INDEX,
    ]
    for point in range(1, len(points) + 1):
        root = tmp_path / f"killed-{point}"
        scenario(root)
        calls.clear()
        kill_at[0] = point
        with pytest.raises(Killed):
            cli.main(command)
        if point == 2:
            # Killed in the sweep: `NEW.md` is complete, its own prose included, and `OLD.md` stays.
            assert b"Prose naming BR-003." in (root / "docs/bugs/BR-003.md").read_bytes()
            assert (root / "docs/bugs/BR-001.md").is_file()
        if point == len(points):
            # Killed at the index write: no OLD.md, an index still listing OLD.
            assert not (root / "docs/bugs/BR-001.md").exists()
            assert "[BR-001]" in (root / INDEX).read_text()
        kill_at[0] = 0
        assert cli.main(command) == 0, (point, capsys.readouterr().err)
        assert tree(root) == expected, point
    capsys.readouterr()


@pytest.mark.parametrize(
    "failure",
    [PermissionError(13, "Permission denied"), Refusal("'notes.md' passes through a symlink")],
)
def test_a_file_the_sweep_cannot_write_is_named_and_finished_later(
    repo: Path, run: Run, monkeypatch: Patch, failure: Exception
) -> None:
    entry(repo, "BR-001")
    write(repo, "notes.md", "BR-001\n")
    write(repo, "other.md", "BR-001\n")
    indexed(run)
    real = project.write_within

    def refusing(root: Path, relative: str, data: bytes, *, exclusive: bool = False) -> None:
        if relative == "notes.md":
            raise failure
        real(root, relative, data, exclusive=exclusive)

    monkeypatch.setattr(writer, "write_within", refusing)
    result = run("bugs", "renumber", "BR-001")
    assert result.code == 1
    assert "notes.md" in result.err
    assert "run `snagbook bugs renumber BR-001` again" in result.err
    assert (repo / "docs/bugs/BR-001.md").is_file()
    assert (repo / "other.md").read_text() == "BR-002\n"
    monkeypatch.setattr(writer, "write_within", real)
    assert run("bugs", "renumber", "BR-001") == (
        0,
        "BR-001 folded into BR-002, which held its text but for `id:`\n",
        "",
    )
    assert (repo / "notes.md").read_text() == "BR-002\n"
    assert not (repo / "docs/bugs/BR-001.md").exists()
    assert run("bugs", "check").code == 0


@pytest.mark.skipif(os.name == "nt" or os.geteuid() == 0, reason="POSIX modes, not root")
def test_a_file_git_cannot_read_is_named(repo: Path, run: Run) -> None:
    entry(repo, "BR-001")
    unreadable = write(repo, "locked.md", "BR-001\n")
    indexed(run)
    unreadable.chmod(0)
    try:
        result = run("bugs", "renumber", "BR-001")
    finally:
        unreadable.chmod(0o644)
    assert result.code == 1
    assert "locked.md" in result.err
    assert (repo / "docs/bugs/BR-001.md").is_file()


def test_an_index_write_failure_says_to_run_the_same_command(
    repo: Path, run: Run, monkeypatch: Patch
) -> None:
    entry(repo, "BR-001")
    indexed(run)

    conftest.refuse_index_writes(monkeypatch)
    result = run("bugs", "renumber", "BR-001")
    assert result.code == 1
    assert result.err == (
        "snagbook: BR-001 is not moved yet: a write failed (Permission denied); once it can be "
        "made, run `snagbook bugs renumber BR-001` again\n"
    )


def test_a_twin_is_folded_and_the_output_says_which(repo: Path, run: Run) -> None:
    for twin in ("BR-001", "BR-003", "BR-004"):
        entry(repo, twin)
    entry(repo, "BR-002", "fixed")
    write(repo, "notes.md", "BR-001\n")
    indexed(run)
    result = run("bugs", "renumber", "BR-001")
    assert result.out == "BR-001 folded into BR-004, which held its text but for `id:`\n"
    assert ids(repo) == {"BR-002": "fixed", "BR-003": "open", "BR-004": "open"}
    assert (repo / "notes.md").read_text() == "BR-004\n"


@pytest.mark.parametrize(
    ("flags", "warned"),
    [
        (
            (),
            "snagbook: warning: `git fetch origin` failed, so numbers on origin's branches were "
            "not counted\n",
        ),
        (("--no-fetch",), ""),
    ],
)
def test_a_dead_origin_warns_unless_fetch_is_off(
    repo: Path, run: Run, flags: tuple[str, ...], warned: str
) -> None:
    entry(repo, "BR-001")
    indexed(run)
    git("remote", "add", "origin", str(repo.parent / "missing.git"))
    assert run("bugs", "renumber", "BR-001", *flags) == (0, "BR-001 moved to BR-002\n", warned)


def test_a_number_taken_while_moving_takes_the_next(
    repo: Path, run: Run, monkeypatch: Patch
) -> None:
    entry(repo, "BR-001")
    indexed(run)
    taken = bug("BR-002").replace("a title", "filed by a parallel run")
    conftest.race_for(monkeypatch, "docs/bugs/BR-002.md", taken)
    assert run("bugs", "renumber", "BR-001").out == "BR-001 moved to BR-003\n"
    assert (repo / "docs/bugs/BR-002.md").read_text() == taken


def in_worktree(path: Path, run: Run, title: str) -> None:
    os.chdir(path)
    assert run("bugs", "new", title, "--severity", "low", "--area", "parser").code == 0


def test_the_collision_procedure_on_real_branches(repo: Path, run: Run) -> None:
    write(repo, "README.md", "a project\n")
    commit("root")
    # Neither worktree can see the other's uncommitted entry: both take BR-001.
    for name in ("a", "b"):
        git("worktree", "add", "-q", "-b", name, str(repo.parent / name))
    in_worktree(repo.parent / "a", run, "first")
    in_worktree(repo.parent / "b", run, "second")
    for name in ("a", "b"):
        os.chdir(repo.parent / name)
        commit(name)
    os.chdir(repo)
    git("merge", "-q", "a")
    os.chdir(repo.parent / "b")
    assert conftest.git_exit("merge", "-q", "main") == 1
    # 1. Abort. 2. Renumber. 3. Commit. 4. Merge again; only the index conflicts.
    git("merge", "--abort")
    assert run("bugs", "renumber", "BR-001").out == "BR-001 moved to BR-002\n"
    commit("renumber BR-001")
    assert conftest.git_exit("merge", "-q", "main") == 1
    assert git("diff", "--name-only", "--diff-filter=U") == f"{INDEX}\n"
    assert run("bugs", "index").code == 0
    git("add", INDEX)
    git("commit", "-q", "--no-edit")
    assert run("bugs", "check") == (0, "bugs check: ok\n", "")
    loaded = load_project()
    titles = {item.id: item.title for item in load_entries(loaded, loaded.ledgers["bugs"])}
    assert titles == {"BR-001": "first", "BR-002": "second"}
