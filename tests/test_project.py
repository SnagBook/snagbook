"""The project: its root, its config, the one path walk and the one write path.

snagbook:fixtures: the identifiers below are sample data, not entries of any ledger.
"""

from __future__ import annotations

import contextlib
import os
import stat
import subprocess
import time
from pathlib import Path
from typing import Any

import pytest
from conftest import DEFAULT, POSIX_ONLY, Patch, bug, write

from snagbook.grammar import EntryError
from snagbook.project import (
    GitTimeout,
    Ledger,
    Project,
    Refusal,
    contained,
    entry_paths,
    git,
    load_entries,
    load_project,
    normalise,
    read_entries,
    read_text,
    remove_within,
    write_within,
)
from snagbook.registers import BUGS, DEBT


def config(root: Path, text: str) -> None:
    write(root, "snagbook.toml", text)


def test_without_a_config_the_root_is_the_toplevel(repo: Path) -> None:
    (repo / "a" / "b").mkdir(parents=True)
    assert load_project().root == repo.resolve()
    assert load_project(repo / "a" / "b").root == repo.resolve()


def test_the_root_is_the_nearest_config_up_from_the_working_directory(
    repo: Path, monkeypatch: Patch
) -> None:
    config(repo, "")
    config(repo / "sub", "")
    (repo / "sub" / "deep").mkdir()
    monkeypatch.chdir(repo / "sub" / "deep")
    assert load_project().root == (repo / "sub").resolve()


def test_a_config_above_the_toplevel_is_not_read(repo: Path) -> None:
    config(repo.parent, "[bugs]\ndirectory = 1\n")
    assert load_project().root == repo.resolve()


def test_a_root_path_with_a_space_and_non_ascii_is_found(repo: Path) -> None:
    root = repo.parent / "a dir \u00e9\u4e2d"
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    (root / "sub").mkdir()
    found = load_project(root / "sub")
    assert found.root == root.resolve()
    write(root, "docs/bugs/BR-001.md", bug("BR-001"))
    assert [entry.path for entry in load_entries(found, found.ledgers["bugs"])] == [
        "docs/bugs/BR-001.md"
    ]


def test_outside_git_is_refused(tmp_path: Path, monkeypatch: Patch) -> None:
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    (tmp_path / "outside").mkdir()
    with pytest.raises(Refusal, match="not inside a git work tree"):
        load_project(tmp_path / "outside")


def test_defaults_without_a_config(repo: Path) -> None:
    found = load_project()
    debt = Ledger(DEBT, "docs/debt", "docs/tech-debt.md", (), True)
    assert found.ledgers == {"bugs": DEFAULT, "debt": debt}
    assert found.allowed_tags is None


def test_a_full_config_is_read(repo: Path) -> None:
    config(
        repo,
        '[debt]\ndirectory = "./debt/"\nindex = "tech-debt.md"\nextra_keys = ["ticket"]\n'
        'check_paths = false\n\n[tags]\nallowed = ["food", "evals-2"]\n',
    )
    found = load_project()
    assert found.ledgers["debt"] == Ledger(DEBT, "debt", "tech-debt.md", ("ticket",), False)
    assert found.allowed_tags == frozenset({"food", "evals-2"})


def test_an_empty_tags_table_allows_any_tag(repo: Path) -> None:
    config(repo, "[tags]\n")
    assert load_project().allowed_tags is None


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("[bugs\n", "snagbook.toml: Expected"),
        ("[other]\n", "unknown table `other`"),
        ("bugs = 1\n", "`bugs` must be a table"),
        ("[bugs]\ncolour = 1\n", "unknown key `bugs.colour`"),
        ("[tags]\nvocabulary = []\n", "unknown key `tags.vocabulary`"),
        ("[bugs]\ndirectory = 1\n", "`bugs.directory` must be a string"),
        ("[bugs]\nindex = []\n", "`bugs.index` must be a string"),
        ('[bugs]\nextra_keys = "ticket"\n', "`bugs.extra_keys` must be a list of strings"),
        ("[bugs]\nextra_keys = [1]\n", "`bugs.extra_keys` must be a list of strings"),
        ('[bugs]\nextra_keys = ["ticket", "severity"]\n', "names the core key `severity`"),
        ('[debt]\ncheck_paths = "yes"\n', "`debt.check_paths` must be true or false"),
        ("[debt]\ncheck_paths = 0\n", "`debt.check_paths` must be true or false"),
        ("[bugs]\ncheck_paths = false\n", "unknown key `bugs.check_paths`"),
        ('[tags]\nallowed = "food"\n', "`tags.allowed` must be a list of strings"),
        (
            '[tags]\nallowed = ["food", "Food"]\n',
            "holds 'Food', which is not a lower-case hyphenated tag",
        ),
        ('[tags]\nallowed = ["a--b"]\n', "holds 'a--b'"),
        ('[bugs]\ndirectory = "../bugs"\n', "leaves the root"),
        ('[bugs]\nindex = ".git/index.md"\n', "`.git`"),
    ],
)
def test_a_config_is_refused(repo: Path, text: str, message: str) -> None:
    config(repo, text)
    with pytest.raises(Refusal, match=message.replace("[", r"\[")):
        load_project()


@pytest.mark.parametrize(
    ("make", "message"),
    [
        (lambda path: path.write_bytes(b"[bugs]\n# \xff\n"), r"snagbook.toml: is not valid UTF-8"),
        (lambda path: path.mkdir(), r"snagbook.toml: is not a regular file"),
        pytest.param(
            lambda path: os.mkfifo(path),  # noqa: PLW0108 - absent on Windows
            r"snagbook.toml: is not a regular file",
            marks=POSIX_ONLY,
        ),
        (lambda path: path.symlink_to(path.parent / "elsewhere.toml"), "symlink"),
    ],
    ids=["not-utf8", "directory", "fifo-not-opened", "symlink"],
)
def test_a_config_that_is_not_a_regular_file_is_refused(
    repo: Path, make: Any, message: str
) -> None:
    write(repo, "elsewhere.toml", "")
    make(repo / "snagbook.toml")
    with pytest.raises(Refusal, match=message):
        load_project()


@pytest.mark.parametrize(
    ("value", "spelled"),
    [
        ("bugs", "bugs"),
        ("./bugs", "bugs"),
        ("bugs/", "bugs"),
        ("bugs/.", "bugs"),
        ("docs//bugs/./", "docs/bugs"),
    ],
)
def test_normalise_spells_a_path_as_the_tree_does(repo: Path, value: str, spelled: str) -> None:
    assert normalise(value) == spelled
    assert contained(repo, value) == repo / spelled


@pytest.mark.parametrize(
    ("value", "message"),
    [
        ("", "names no path"),
        (".", "names no path"),
        ("./", "names no path"),
        ("/abs", "absolute"),
        ("C:/x", "absolute"),
        ("../x", "leaves the root"),
        ("a/../b", "leaves the root"),
        ("a\\b", "backslash"),
        (".git/config", "`.git`"),
        (".GIT/config", "`.git`"),
        ("x/.git/y", "`.git`"),
        ("x/.Git", "`.git`"),
    ],
)
def test_contained_refuses(repo: Path, value: str, message: str) -> None:
    with pytest.raises(Refusal, match=message):
        contained(repo, value)


@pytest.mark.parametrize(
    ("link", "target", "reach", "at"),
    [
        ("docs/bugs", "target", lambda root: contained(root, "docs/bugs"), "docs/bugs"),
        ("docs", "target", lambda root: contained(root, "docs/bugs/BR-001.md"), "docs"),
        ("docs", "target", lambda root: load_project(), "docs"),
        ("docs", "nowhere", lambda root: contained(root, "docs/bugs"), "docs"),
    ],
    ids=["last-component", "middle-component", "default-path-no-config", "dangling"],
)
def test_a_symlink_on_the_path_is_refused(
    repo: Path, link: str, target: str, reach: Any, at: str
) -> None:
    (repo / "target" / "bugs").mkdir(parents=True)
    (repo / link).parent.mkdir(exist_ok=True)
    (repo / link).symlink_to(repo / target, target_is_directory=True)
    with pytest.raises(Refusal, match=f"symlink at '{at}'"):
        reach(repo)


def test_the_walk_stops_where_the_path_stops_existing(repo: Path) -> None:
    write(repo, "docs", "a file, not a directory")
    assert contained(repo, "docs/bugs/BR-001.md") == repo / "docs" / "bugs" / "BR-001.md"
    assert contained(repo, "new/deeper") == repo / "new" / "deeper"


def test_a_case_variant_spelling_is_refused_where_the_filesystem_folds_case(repo: Path) -> None:
    (repo / "docs" / "bugs").mkdir(parents=True)
    if not (repo / "docs" / "Bugs").exists():
        pytest.skip("this filesystem does not fold case")
    with pytest.raises(Refusal, match="'Bugs' is not spelled as its directory lists it"):
        contained(repo, "docs/Bugs")


def test_a_spelling_the_parent_does_not_list_is_refused(repo: Path, monkeypatch: Patch) -> None:
    # A case-preserving filesystem that folds case finds `docs` and lists it as `DOCS`.
    (repo / "docs").mkdir()
    listdir = os.listdir
    monkeypatch.setattr(os, "listdir", lambda path: [name.upper() for name in listdir(path)])
    with pytest.raises(Refusal, match="'docs' is not spelled as its directory lists it"):
        contained(repo, "docs")


def test_write_within_creates_directories_and_keeps_lf(repo: Path) -> None:
    write_within(repo, "docs/bugs/BR-001.md", b"a\nb\r\nc\n")
    assert (repo / "docs" / "bugs" / "BR-001.md").read_bytes() == b"a\nb\r\nc\n"
    assert sorted(os.listdir(repo / "docs" / "bugs")) == ["BR-001.md"]


def flaky_replace(monkeypatch: Patch, refusals: float) -> list[float]:
    """`os.replace` refusing its first `refusals` calls; the list holds each pause taken."""
    real = os.replace
    calls = [0]
    pauses: list[float] = []

    def replacing(source: Path, target: Path) -> None:
        calls[0] += 1
        if calls[0] <= refusals:
            raise PermissionError(13, "Access is denied")
        real(source, target)

    monkeypatch.setattr(os, "replace", replacing)
    monkeypatch.setattr(time, "sleep", pauses.append)
    return pauses


@pytest.mark.parametrize(
    ("refusals", "pauses", "content"),
    [(2, [0.05, 0.05], b"new\n"), (float("inf"), [0.05] * 4, b"old\n")],
    ids=["transient-refusal-retried", "lasting-refusal-raised-after-the-bound"],
)
def test_a_refused_replace(
    repo: Path, monkeypatch: Patch, refusals: float, pauses: list[float], content: bytes
) -> None:
    write(repo, "docs/index.md", "old\n")
    taken = flaky_replace(monkeypatch, refusals)
    with contextlib.suppress(PermissionError):
        write_within(repo, "docs/index.md", b"new\n")
    assert taken == pauses
    assert (repo / "docs/index.md").read_bytes() == content
    assert os.listdir(repo / "docs") == ["index.md"]


@POSIX_ONLY
def test_write_within_keeps_an_existing_files_mode(repo: Path) -> None:
    path = write(repo, "tool.sh", "old\n")
    path.chmod(0o755)
    write_within(repo, "tool.sh", b"new\n")
    assert path.read_bytes() == b"new\n"
    assert stat.S_IMODE(path.stat().st_mode) == 0o755


@POSIX_ONLY
def test_a_new_file_follows_the_umask(repo: Path) -> None:
    previous = os.umask(0o022)
    try:
        write_within(repo, "new.md", b"x\n")
    finally:
        os.umask(previous)
    assert stat.S_IMODE((repo / "new.md").stat().st_mode) == 0o644


def test_a_failed_replace_leaves_no_temp_file(repo: Path, monkeypatch: Patch) -> None:
    write(repo, "docs/index.md", "old\n")

    def fail(*_: Any) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", fail)
    with pytest.raises(OSError, match="disk full"):
        write_within(repo, "docs/index.md", b"new\n")
    assert os.listdir(repo / "docs") == ["index.md"]
    assert (repo / "docs" / "index.md").read_bytes() == b"old\n"


def test_an_exclusive_write_never_replaces(repo: Path) -> None:
    write(repo, "docs/bugs/BR-001.md", "first\n")
    with pytest.raises(FileExistsError):
        write_within(repo, "docs/bugs/BR-001.md", b"second\n", exclusive=True)
    assert (repo / "docs" / "bugs" / "BR-001.md").read_bytes() == b"first\n"
    assert os.listdir(repo / "docs" / "bugs") == ["BR-001.md"]
    write_within(repo, "docs/bugs/BR-002.md", b"new\n", exclusive=True)
    assert sorted(os.listdir(repo / "docs" / "bugs")) == ["BR-001.md", "BR-002.md"]


def test_a_write_through_a_symlink_is_refused(repo: Path) -> None:
    (repo / "target").mkdir()
    (repo / "docs").symlink_to(repo / "target", target_is_directory=True)
    with pytest.raises(Refusal, match="symlink"):
        write_within(repo, "docs/index.md", b"x\n")
    assert os.listdir(repo / "target") == []


def test_remove_within_removes_a_file(repo: Path) -> None:
    write(repo, "docs/bugs/BR-001.md", "x\n")
    remove_within(repo, "docs/bugs/BR-001.md")
    assert os.listdir(repo / "docs" / "bugs") == []


def test_remove_within_refuses_outside_the_root_and_through_a_symlink(repo: Path) -> None:
    outside = write(repo.parent, "outside.md", "x\n")
    with pytest.raises(Refusal, match="leaves the root"):
        remove_within(repo, "../outside.md")
    (repo / "docs").symlink_to(repo.parent, target_is_directory=True)
    with pytest.raises(Refusal, match="symlink"):
        remove_within(repo, "docs/outside.md")
    assert outside.read_bytes() == b"x\n"


def test_read_text_translates_line_ends(repo: Path) -> None:
    write(repo, "a.md", "a\r\nb\rc\n")
    assert read_text(repo, "a.md") == "a\nb\nc\n"
    assert read_text(repo, "a.md", raw=True) == "a\r\nb\rc\n"


@pytest.mark.parametrize(
    ("make", "message"),
    [
        (lambda path: path.write_bytes(b"\xff\n"), "a.md: is not valid UTF-8"),
        (lambda path: path.mkdir(), "a.md: is not a regular file"),
        (lambda path: None, "a.md: could not be read"),
        (lambda path: path.symlink_to(path.parent / "b.md"), "symlink at 'a.md'"),
    ],
)
def test_read_text_refuses_what_it_cannot_read(repo: Path, make: Any, message: str) -> None:
    write(repo, "b.md", "x\n")
    make(repo / "a.md")
    with pytest.raises(EntryError, match=message):
        read_text(repo, "a.md")


def test_entry_paths_are_the_prefixed_markdown_files_directly_in_the_directory(
    repo: Path,
) -> None:
    found = Project(repo, {}, None)
    assert entry_paths(found, DEFAULT) == []
    for name in ("BR-002.md", "BR-001.md", "BR-x.md", "BR-003.txt", "TD-001.md", "notes.md"):
        write(repo, f"docs/bugs/{name}", "x\n")
    write(repo, "docs/bugs/audits/BR-004.md", "x\n")
    assert entry_paths(found, DEFAULT) == [
        "docs/bugs/BR-001.md",
        "docs/bugs/BR-002.md",
        "docs/bugs/BR-x.md",
    ]


def test_read_entries_returns_every_good_entry_and_every_error(repo: Path) -> None:
    found = Project(repo, {}, None)
    write(repo, "docs/bugs/BR-1000.md", bug("BR-1000"))
    write(repo, "docs/bugs/BR-999.md", bug("BR-999"))
    write(repo, "docs/bugs/BR-002.md", "no frontmatter\n")
    (repo / "docs" / "bugs" / "BR-003.md").write_bytes(b"\xff")
    entries, errors = read_entries(found, DEFAULT)
    assert [entry.id for entry in entries] == ["BR-999", "BR-1000"]
    assert [str(error).split(":")[0] for error in errors] == [
        "docs/bugs/BR-002.md",
        "docs/bugs/BR-003.md",
    ]
    with pytest.raises(EntryError, match=r"docs/bugs/BR-002.md"):
        load_entries(found, DEFAULT)


def test_load_entries_sorts_by_number_and_reads_extra_keys(repo: Path) -> None:
    found = Project(repo, {}, None)
    write(repo, "docs/bugs/BR-1000.md", bug("BR-1000"))
    write(repo, "docs/bugs/BR-999.md", bug("BR-999").replace("found:", "ticket: T-1\nfound:"))
    entries = load_entries(found, Ledger(BUGS, "docs/bugs", "x.md", ("ticket",), True))
    assert [(entry.id, entry.extra) for entry in entries] == [
        ("BR-999", {"ticket": "T-1"}),
        ("BR-1000", {"ticket": ""}),
    ]


def test_git_reads_output_as_bytes_decoded_once(repo: Path) -> None:
    done = git(repo, "-c", "core.sample=a\rb\u00e9", "config", "core.sample")
    assert (done.returncode, done.stdout, done.stderr) == (0, "a\rb\u00e9\n", "")


def test_git_has_no_stdin_no_prompt_and_a_bound(repo: Path, monkeypatch: Patch) -> None:
    seen: dict[str, Any] = {}

    def record(argv: list[str], **kwargs: Any) -> subprocess.CompletedProcess[bytes]:
        seen.update(kwargs, argv=argv)
        return subprocess.CompletedProcess(argv, 0, b"", b"")

    monkeypatch.setattr(subprocess, "run", record)
    git(repo, "status", timeout=7)
    assert seen["argv"] == ["git", "status"]
    assert seen["stdin"] is subprocess.DEVNULL
    assert seen["env"]["GIT_TERMINAL_PROMPT"] == "0"
    assert seen["timeout"] == 7
    assert seen["cwd"] == repo


@pytest.mark.parametrize(
    ("raised", "call", "message"),
    [
        (subprocess.TimeoutExpired("git", 10), ("fetch",), "did not finish within 10 s"),
        (FileNotFoundError("git"), ("status",), "git is not installed"),
    ],
    ids=["timeout", "missing"],
)
def test_a_git_that_cannot_answer_is_a_refusal(
    repo: Path, monkeypatch: Patch, raised: Exception, call: tuple[str, ...], message: str
) -> None:
    def failing(*_: Any, **__: Any) -> None:
        raise raised

    monkeypatch.setattr(subprocess, "run", failing)
    with pytest.raises(Refusal, match=message) as caught:
        git(repo, *call, timeout=10)
    assert isinstance(caught.value, GitTimeout) is isinstance(raised, subprocess.TimeoutExpired)
