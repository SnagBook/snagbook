"""The clean room: the `snagbook` on `PATH` walks a whole ledger in a repository made here.

Nothing is configured: no `snagbook.toml`, an empty `HOME`, a working directory outside any
checkout. Every step checks its exit code, the first wrong one stops the walk, and `HOME` must still
be empty at the end, since the ledger is all the state there is.

snagbook:fixtures: the identifiers below are sample data, not entries of any ledger.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

_IDENTITY = {
    **{f"GIT_{role}_NAME": "Clean Room" for role in ("AUTHOR", "COMMITTER")},
    **{f"GIT_{role}_EMAIL": "clean-room@example.invalid" for role in ("AUTHOR", "COMMITTER")},
}


class WrongExit(Exception):
    """A step did not end as it must; the walk proves nothing past it."""


def step(cwd: Path, *argv: str, expect: int = 0) -> str:
    """Run `argv` in `cwd`, print it and what it said, and return its stdout."""
    done = subprocess.run(
        argv,
        cwd=cwd,
        env={**os.environ, **_IDENTITY},
        stdin=subprocess.DEVNULL,
        capture_output=True,
        encoding="utf-8",
        timeout=120,
        check=False,
    )
    print(f"$ {' '.join(argv)}\n{done.stdout}{done.stderr}exit {done.returncode}", flush=True)
    if done.returncode != expect:
        raise WrongExit(f"{' '.join(argv)!r} exited {done.returncode}, expected {expect}")
    return done.stdout


def require(claim: bool, what: str) -> None:
    if not claim:
        raise WrongExit(what)


def outside_any_checkout() -> None:
    inside = subprocess.run(
        ["git", "rev-parse", "--is-inside-work-tree"],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        check=False,
    )
    require(inside.returncode != 0, "run this from a directory outside any checkout")


def walk(repo: Path) -> None:
    """`new`, `check`, `index`, `renumber`, then a branch deleting an entry and a red `--base`."""
    step(repo.parent, "git", "init", "--quiet", "--initial-branch=main", str(repo))

    def snagbook(*args: str, expect: int = 0) -> str:
        return step(repo, "snagbook", "bugs", *args, expect=expect)

    def commit(message: str) -> None:
        step(repo, "git", "add", "-A")
        step(repo, "git", "commit", "--quiet", "-m", message)

    require(snagbook("check") == "bugs check: ok\n", "an empty ledger is not ok")
    filed = snagbook("new", "the first defect", "--severity", "low", "--area", "parser")
    require(filed == "docs/bugs/BR-001.md\n", "the first entry is not BR-001")
    require((repo / "docs/bugs/BR-001.md").is_file(), "`new` wrote no entry")
    require((repo / "docs/bug-reports.md").is_file(), "`new` wrote no index")
    (repo / "notes.md").write_text("see BR-001\n", encoding="utf-8")
    filed = snagbook("new", "the second defect", "--severity", "medium", "--area", "cli")
    require(filed == "docs/bugs/BR-002.md\n", "the second entry is not BR-002")
    snagbook("check")
    require("already current" in snagbook("index"), "`new` left the index stale")
    commit("two entries and a note")

    (repo / "docs/bug-reports.md").write_text("# Bug reports\n", encoding="utf-8")
    snagbook("check", expect=1)
    require("regenerated" in snagbook("index"), "`index` did not repair the index")

    moved = snagbook("renumber", "BR-001")
    require(moved == "BR-001 moved to BR-003\n", "the move did not take the next number")
    require(not (repo / "docs/bugs/BR-001.md").exists(), "`renumber` left the old entry")
    require((repo / "docs/bugs/BR-003.md").is_file(), "`renumber` wrote no new entry")
    note = (repo / "notes.md").read_text(encoding="utf-8")
    require(note == "see BR-003\n", "`renumber` did not sweep the note")
    snagbook("check")
    commit("the first entry moved")

    step(repo, "git", "switch", "--quiet", "--create", "delete-an-entry")
    step(repo, "git", "rm", "--quiet", "docs/bugs/BR-002.md")
    # `index` refuses a row with no entry behind it, so the row goes by hand, as it would.
    index = repo / "docs/bug-reports.md"
    rows = index.read_text(encoding="utf-8").splitlines(keepends=True)
    index.write_text("".join(row for row in rows if "BR-002" not in row), encoding="utf-8")
    require("regenerated" in snagbook("index"), "`index` left the index as it was")
    commit("an entry deleted")
    snagbook("check")
    removed = snagbook("check", "--base", "main", expect=1)
    require("docs/bugs/BR-002.md: [entry-removed]" in removed, "`--base` missed the deletion")


def main() -> int:
    home = Path.home()
    try:
        require(shutil.which("snagbook") is not None, "no `snagbook` on PATH")
        require(not any(home.iterdir()), f"HOME is not empty: {home}")
        outside_any_checkout()
        step(Path.cwd(), "snagbook", "--version")
        with tempfile.TemporaryDirectory(prefix="clean-room-") as scratch:
            walk(Path(scratch) / "repo")
        require(not any(home.iterdir()), f"the walk left state in HOME: {home}")
    except WrongExit as wrong:
        print(f"clean room: FAILED: {wrong}", file=sys.stderr)
        return 1
    print("clean room: ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
