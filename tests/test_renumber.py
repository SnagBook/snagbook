"""`renumber OLD`: write `NEW`, sweep, delete `OLD`, the index; what is on disk says how far a run
got, so the same command finishes a killed one. No pointer is left at the old number.

snagbook:fixtures: the identifiers below are sample data, not entries of any ledger.
"""

from __future__ import annotations

import os
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest
from conftest import Result, bug, git, write

from snagbook import cli, index, project
from snagbook import write as writer
from snagbook.project import Refusal, load_entries, load_project

Run = Callable[..., Result]
INDEX = "docs/bug-reports.md"


def entry(root: Path, identifier: str, status: str = "open", *, body: str = "") -> None:
    write(root, f"docs/bugs/{identifier}.md", bug(identifier, status, body=body))


def related(root: Path, identifier: str, *named: str) -> None:
    text = bug(identifier).replace("found:", f"related: [{', '.join(named)}]\nfound:")
    write(root, f"docs/bugs/{identifier}.md", text)


def commit(message: str = "work") -> None:
    git("add", "-A")
    git("commit", "-qm", message, "--allow-empty")


def tree(root: Path) -> dict[str, bytes]:
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in sorted(root.rglob("*"))
        if path.is_file() and ".git" not in path.relative_to(root).parts
    }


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
    assert moved == bug("BR-003", body="The moved entry's own prose names BR-001.\n")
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


@pytest.mark.skipif(os.name == "nt", reason="POSIX modes")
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


def malformed(root: Path) -> str:
    entry(root, "BR-001")
    return "BR-01"


def void(root: Path) -> str:
    write(root, "docs/bugs/BR-001.md", bug("BR-001", "void").replace("a title", "never issued"))
    return "BR-001"


def unparsable_sibling(root: Path) -> str:
    entry(root, "BR-001")
    write(root, "docs/bugs/BR-002.md", "no frontmatter\n")
    return "BR-001"


def foreign_index(root: Path) -> str:
    entry(root, "BR-001")
    write(root, INDEX, "# Bugs\n\n## Open (1)\n\nhand-written notes\n")
    return "BR-001"


def missing_but_mentioned(root: Path) -> str:
    entry(root, "BR-002")
    write(root, "notes.md", "BR-001 went somewhere\n")
    return "BR-001"


@pytest.mark.parametrize(
    ("layout", "said"),
    [
        (malformed, "'BR-01' is not an identifier like BR-nnn"),
        (void, "BR-001 is `void`: it holds nothing to move"),
        (unparsable_sibling, "docs/bugs/BR-002.md: no `---` frontmatter"),
        (foreign_index, "'hand-written notes'"),
        (missing_but_mentioned, "notes.md still mentions BR-001"),
    ],
)
def test_refused_with_nothing_written(
    repo: Path, run: Run, layout: Callable[[Path], str], said: str
) -> None:
    old = layout(repo)
    before = tree(repo)
    result = run("bugs", "renumber", old)
    assert result.code == 2
    assert said in result.err
    assert tree(repo) == before


def test_nothing_to_move_exits_0(repo: Path, run: Run) -> None:
    result = run("bugs", "renumber", "BR-001")
    assert result == (0, "BR-001 has no entry file and nothing mentions it: nothing to move\n", "")
    assert tree(repo) == {}


def test_a_marked_file_is_not_a_mention_of_a_missing_entry(repo: Path, run: Run) -> None:
    write(repo, "sample.md", "snagbook:fixtures\nBR-001 is sample data\n")
    assert "nothing to move" in run("bugs", "renumber", "BR-001").out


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


class Killed(BaseException):
    """A kill: not an `Exception`, so `main` does not turn it into an exit code."""


def scenario(root: Path) -> None:
    """A ledger whose move makes every kind of write: `NEW`, three sweeps, the delete, the
    index."""
    root.mkdir()
    subprocess.run(["git", "init", "-q", "--initial-branch=main", str(root)], check=True)
    os.chdir(root)
    entry(root, "BR-001", body="Prose naming no number.\n")
    related(root, "BR-002", "BR-001")
    write(root, "notes.md", "BR-001\n")
    write(root, "src/code.py", "# BR-001\n")
    loaded = load_project(root)
    index.regenerate(loaded, loaded.ledgers["bugs"])
    commit("ledger")


def test_every_kill_point_is_finished_by_the_same_command(
    tmp_path: Path, repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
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
        if point == len(points):
            # Killed at the index write: no OLD.md, an index still listing OLD.
            assert not (root / "docs/bugs/BR-001.md").exists()
            assert "[BR-001]" in (root / INDEX).read_text()
        kill_at[0] = 0
        assert cli.main(command) == 0, (point, capsys.readouterr().err)
        assert tree(root) == expected, point
    capsys.readouterr()


def test_prose_naming_the_old_number_needs_a_hand_edit_to_finish(
    repo: Path, run: Run, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The sweep leaves the moved entry's prose, so row 2 of the table sees a mention: refused,
    # naming the file, and finished once a person has edited it.
    entry(repo, "BR-001", body="Prose naming BR-001.\n")
    indexed(run)

    def killed(root: Path, relative: str, data: bytes, *, exclusive: bool = False) -> None:
        raise Killed

    with monkeypatch.context() as patch:
        patch.setattr(index, "write_within", killed)
        with pytest.raises(Killed):
            cli.main(["bugs", "renumber", "BR-001"])
    result = run("bugs", "renumber", "BR-001")
    assert result.code == 2
    assert "docs/bugs/BR-002.md still mentions BR-001" in result.err
    write(repo, "docs/bugs/BR-002.md", bug("BR-002", body="Prose naming no number.\n"))
    assert run("bugs", "renumber", "BR-001").code == 0
    assert "BR-001" not in (repo / INDEX).read_text()
    assert run("bugs", "check").code == 0


@pytest.mark.parametrize(
    "failure",
    [PermissionError(13, "Permission denied"), Refusal("'notes.md' passes through a symlink")],
)
def test_a_file_the_sweep_cannot_write_is_named_and_finished_later(
    repo: Path, run: Run, monkeypatch: pytest.MonkeyPatch, failure: Exception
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
    repo: Path, run: Run, monkeypatch: pytest.MonkeyPatch
) -> None:
    entry(repo, "BR-001")
    indexed(run)

    def refused(root: Path, relative: str, data: bytes, *, exclusive: bool = False) -> None:
        raise PermissionError(13, "Permission denied", str(root / relative))

    monkeypatch.setattr(index, "write_within", refused)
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


def test_a_fetch_warning_is_printed(repo: Path, run: Run) -> None:
    entry(repo, "BR-001")
    indexed(run)
    git("remote", "add", "origin", str(repo.parent / "missing.git"))
    result = run("bugs", "renumber", "BR-001")
    assert result.code == 0
    assert "`git fetch origin` failed" in result.err


def test_no_fetch_is_accepted(repo: Path, run: Run) -> None:
    entry(repo, "BR-001")
    indexed(run)
    git("remote", "add", "origin", str(repo.parent / "missing.git"))
    assert run("bugs", "renumber", "BR-001", "--no-fetch") == (0, "BR-001 moved to BR-002\n", "")


def test_a_number_taken_while_moving_takes_the_next(
    repo: Path, run: Run, monkeypatch: pytest.MonkeyPatch
) -> None:
    entry(repo, "BR-001")
    indexed(run)
    real = project.write_within
    taken = bug("BR-002").replace("a title", "filed by a parallel run")

    def racing(root: Path, relative: str, data: bytes, *, exclusive: bool = False) -> None:
        if relative == "docs/bugs/BR-002.md":
            write(root, relative, taken)
        real(root, relative, data, exclusive=exclusive)

    monkeypatch.setattr(writer, "write_within", racing)
    assert run("bugs", "renumber", "BR-001").out == "BR-001 moved to BR-003\n"
    assert (repo / "docs/bugs/BR-002.md").read_text() == taken


def merge_main() -> int:
    return subprocess.run(
        ["git", "merge", "-q", "main"], capture_output=True, check=False
    ).returncode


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
    assert merge_main() == 1
    # 1. Abort. 2. Renumber. 3. Commit. 4. Merge again; only the index conflicts.
    git("merge", "--abort")
    assert run("bugs", "renumber", "BR-001").out == "BR-001 moved to BR-002\n"
    commit("renumber BR-001")
    assert merge_main() == 1
    assert git("diff", "--name-only", "--diff-filter=U") == f"{INDEX}\n"
    assert run("bugs", "index").code == 0
    git("add", INDEX)
    git("commit", "-q", "--no-edit")
    assert run("bugs", "check") == (0, "bugs check: ok\n", "")
    loaded = load_project()
    titles = {item.id: item.title for item in load_entries(loaded, loaded.ledgers["bugs"])}
    assert titles == {"BR-001": "first", "BR-002": "second"}
