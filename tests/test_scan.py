"""The scan: one `git grep` for identifier mentions, asked of git itself in real repositories.

snagbook:fixtures: the identifiers below are sample data, not entries of any ledger.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from conftest import POSIX_NOT_ROOT, POSIX_ONLY, Run, entry, git, write

from snagbook.project import Refusal, load_project
from snagbook.scan import FIXTURE_MARKER, files_naming, marked, mentions


def found(root: Path) -> dict[str, list[tuple[str, int]]]:
    project = load_project(root)
    return mentions(project, project.ledgers["bugs"])


def naming(root: Path, identifier: str) -> tuple[list[str], list[str]]:
    project = load_project(root)
    return files_naming(project, project.ledgers["bugs"], identifier)


def test_tracked_and_untracked_files_are_found_and_ignored_ones_are_not(repo: Path) -> None:
    write(repo, "tracked.md", "BR-001\n")
    write(repo, "untracked.md", "one\nBR-002\n")
    write(repo, "ignored.md", "BR-003\n")
    write(repo, ".gitignore", "ignored.md\n")
    git("add", "tracked.md")
    assert found(repo) == {"BR-001": [("tracked.md", 1)], "BR-002": [("untracked.md", 2)]}


def test_a_deleted_tracked_file_a_symlink_and_a_binary_are_skipped(repo: Path) -> None:
    write(repo, "gone.md", "BR-001\n")
    write(repo, "target.md", "BR-002\n")
    (repo / "tracked-link.md").symlink_to("target.md")
    git("add", "gone.md", "tracked-link.md")
    git("commit", "-qm", "files")
    (repo / "gone.md").unlink()
    (repo / "untracked-link.md").symlink_to("target.md")
    (repo / "data.bin").write_bytes(b"BR-003\0binary")
    assert found(repo) == {"BR-002": [("target.md", 1)]}


def test_latin_1_text_is_searched(repo: Path) -> None:
    (repo / "latin.md").write_bytes(b"caf\xe9 BR-005\n")
    assert found(repo) == {"BR-005": [("latin.md", 1)]}


def test_only_whole_identifiers_of_three_or_more_digits_match(repo: Path) -> None:
    write(repo, "a.md", "BR-0031 XBR-003 BR-003x BR-03 BR-004 BR-004\n")
    assert found(repo) == {"BR-0031": [("a.md", 1)], "BR-004": [("a.md", 1), ("a.md", 1)]}


def test_a_repository_with_no_commits_is_searched(repo: Path) -> None:
    write(repo, "a.md", "BR-001\n")
    assert git("rev-list", "--all") == ""
    assert found(repo) == {"BR-001": [("a.md", 1)]}


def test_a_project_and_one_nested_in_it_see_only_themselves(repo: Path) -> None:
    write(repo, "outside.md", "BR-001\n")
    write(repo, "sub/snagbook.toml", "")
    write(repo, "sub/deep/inside.md", "BR-001 BR-002\n")
    assert found(repo / "sub") == {
        "BR-001": [("deep/inside.md", 1)],
        "BR-002": [("deep/inside.md", 1)],
    }
    assert found(repo) == {"BR-001": [("outside.md", 1)]}
    assert naming(repo, "BR-001") == (["outside.md"], [])


def test_a_users_grep_and_colour_config_changes_nothing(repo: Path) -> None:
    write(repo, "sub/snagbook.toml", "")
    write(repo, "sub/a.md", "x BR-001\n")
    write(repo, "sub/b.md", f"{FIXTURE_MARKER}\n")
    for key, value in (("grep.fullName", "true"), ("grep.column", "true"), ("color.ui", "always")):
        git("config", key, value)
    assert found(repo / "sub") == {"BR-001": [("a.md", 1)]}
    assert marked(load_project(repo / "sub")) == {"b.md"}


@POSIX_ONLY
def test_a_name_with_a_newline_or_non_ascii_survives(repo: Path) -> None:
    write(repo, "caf\u00e9\nline.md", "BR-001\n")
    assert found(repo) == {"BR-001": [("caf\u00e9\nline.md", 1)]}


def test_no_match_is_an_empty_result(repo: Path) -> None:
    write(repo, "a.md", "nothing here\n")
    assert found(repo) == {}
    assert marked(load_project(repo)) == frozenset()


def test_a_git_failure_is_a_refusal(repo: Path) -> None:
    project = load_project(repo)
    write(repo, ".git/config", "[core\n")
    ledger = project.ledgers["bugs"]
    for call in (
        lambda: mentions(project, ledger),
        lambda: marked(project),
        lambda: files_naming(project, ledger, "BR-001"),
    ):
        with pytest.raises(Refusal, match="git grep"):
            call()


def test_a_file_holding_the_marker_anywhere_is_marked(repo: Path) -> None:
    write(repo, "far.md", "x" * 5000 + f"\n{FIXTURE_MARKER}\n")
    write(repo, "names-it.md", f"the marker is `{FIXTURE_MARKER}`\n")
    write(repo, "plain.md", "snagbook fixtures\n")
    assert marked(load_project(repo)) == {"far.md", "names-it.md"}


def test_a_marked_file_and_the_index_are_left_out(repo: Path) -> None:
    write(repo, "sample.md", f"{FIXTURE_MARKER} BR-001\n")
    write(repo, "docs/bug-reports.md", "BR-001\n")
    write(repo, "b.md", "BR-001\n")
    assert found(repo) == {"BR-001": [("b.md", 1)]}
    assert naming(repo, "BR-001") == (["b.md"], [])


def test_files_naming_names_each_file_once_by_whole_word(repo: Path) -> None:
    write(repo, "a.md", "BR-001 and BR-001\n")
    write(repo, "b.md", "BR-0010 XBR-001\n")
    write(repo, "c.md", "BR-001\n")
    assert naming(repo, "BR-001") == (["a.md", "c.md"], [])


@POSIX_NOT_ROOT
def test_files_naming_returns_what_git_says_of_an_unreadable_file(repo: Path) -> None:
    write(repo, "a.md", "BR-001\n")
    write(repo, "locked.md", "BR-001\n").chmod(0)
    paths, errors = naming(repo, "BR-001")
    assert paths == ["a.md"]
    assert errors
    assert all("locked.md" in line for line in errors)


def test_a_symlink_or_a_directory_named_like_an_entry_is_unreadable(repo: Path, run: Run) -> None:
    # The link's target is a valid entry: had it been followed, there would be no finding.
    entry(repo, "BR-002", directory="elsewhere")
    entry(repo, "BR-001")
    (repo / "docs/bugs/BR-002.md").symlink_to(repo / "elsewhere/BR-002.md")
    (repo / "docs/bugs/BR-003.md").mkdir()
    result = run("bugs", "check", "--json")
    unreadable = [
        (finding["path"], finding["message"])
        for finding in json.loads(result.out)["findings"]
        if finding["rule"] == "unreadable-entry"
    ]
    assert result.code == 1
    assert [path for path, _ in unreadable] == ["docs/bugs/BR-002.md", "docs/bugs/BR-003.md"]
    assert "symlink" in unreadable[0][1]
    assert "not a regular file" in unreadable[1][1]
