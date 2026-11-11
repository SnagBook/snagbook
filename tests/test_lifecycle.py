"""Uninstalling the tool: after `new`, `index` and `check`, the entry file and the index are the
only files added, plain text that reads without the tool; `.git` gains nothing and `HOME` stays
empty.

snagbook:fixtures: the identifiers below are sample data, not entries of any ledger.
"""

from __future__ import annotations

from pathlib import Path

from conftest import INDEX, Run, commit

NEW = ("bugs", "new", "a later bug", "--severity", "low", "--area", "parser", "--no-fetch")


def everything_under(top: Path) -> set[str]:
    return {path.relative_to(top).as_posix() for path in top.rglob("*")}


def test_uninstall_leaves_plain_files_and_no_state_anywhere_else(
    repo: Path, run: Run, tmp_path: Path
) -> None:
    commit("first")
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
