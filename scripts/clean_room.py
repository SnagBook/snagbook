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
from typing import NamedTuple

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


class Layout(NamedTuple):
    register: str
    prefix: str
    directory: str
    index: str


def commit(repo: Path, message: str) -> None:
    step(repo, "git", "add", "-A")
    step(repo, "git", "commit", "--quiet", "-m", message)


def lifecycle(repo: Path, layout: Layout, new: list[str]) -> None:
    """What the two registers share: `new`, `check`, `index`, `renumber`, then a branch deleting
    an entry and a red `--base`. `new` is the arguments of one entry, after its title."""

    register, prefix, directory, index = layout

    def snagbook(*args: str, expect: int = 0) -> str:
        return step(repo, "snagbook", register, *args, expect=expect)

    first, second = f"{directory}/{prefix}-001.md", f"{directory}/{prefix}-002.md"
    note = repo / f"notes-{register}.md"
    require(snagbook("check") == f"{register} check: ok\n", "an empty ledger is not ok")
    require(snagbook("new", "the first entry", *new) == f"{first}\n", "the first is not 001")
    require((repo / first).is_file(), "`new` wrote no entry")
    require((repo / index).is_file(), "`new` wrote no index")
    note.write_text(f"see {prefix}-001\n", encoding="utf-8")
    require(snagbook("new", "the second entry", *new) == f"{second}\n", "the second is not 002")
    if "FILL:" in (repo / first).read_text(encoding="utf-8"):
        # A debt entry is red until its three body lines are filled, and says which they are.
        require("unfilled-body-line" in snagbook("check", expect=1), "an unfilled entry is ok")
        for entry in (repo / first, repo / second):
            text = entry.read_text(encoding="utf-8")
            entry.write_text(text.replace("FILL: \u2026", "filled in"), encoding="utf-8")
    snagbook("check")
    require("already current" in snagbook("index"), "`new` left the index stale")
    commit(repo, f"{register}: two entries and a note")

    (repo / index).write_text("# Index\n", encoding="utf-8")
    snagbook("check", expect=1)
    require("regenerated" in snagbook("index"), "`index` did not repair the index")

    moved = snagbook("renumber", f"{prefix}-001")
    require(
        moved == f"{prefix}-001 moved to {prefix}-003\n", "the move did not take the next number"
    )
    require(not (repo / first).exists(), "`renumber` left the old entry")
    require((repo / f"{directory}/{prefix}-003.md").is_file(), "`renumber` wrote no new entry")
    require(note.read_text(encoding="utf-8") == f"see {prefix}-003\n", "`renumber` missed the note")
    snagbook("check")
    commit(repo, f"{register}: the first entry moved")

    step(repo, "git", "switch", "--quiet", "--create", f"delete-{register}")
    step(repo, "git", "rm", "--quiet", second)
    # `index` refuses a row with no entry behind it, so the row goes by hand, as it would.
    rows = (repo / index).read_text(encoding="utf-8").splitlines(keepends=True)
    kept = "".join(row for row in rows if f"{prefix}-002" not in row)
    (repo / index).write_text(kept, encoding="utf-8")
    require("regenerated" in snagbook("index"), "`index` left the index as it was")
    commit(repo, f"{register}: an entry deleted")
    snagbook("check")
    removed = snagbook("check", "--base", "main", expect=1)
    require(f"{second}: [entry-removed]" in removed, "`--base` missed the deletion")
    step(repo, "git", "switch", "--quiet", "main")


def walk(repo: Path) -> None:
    """Both registers' lifecycle, then debt's red-then-green body, `touching` and `tagged`."""
    step(repo.parent, "git", "init", "--quiet", "--initial-branch=main", str(repo))
    (repo / "src").mkdir()
    (repo / "src/app.py").write_text("x = 1\n", encoding="utf-8")
    commit(repo, "a source file")

    bug = ["--severity", "low", "--area", "parser", "--tags", "alpha"]
    lifecycle(repo, Layout("bugs", "BR", "docs/bugs", "docs/bug-reports.md"), bug)

    debt = ["--category", "dup", "--area", "parser", "--impact", "high", "--size", "S"]
    debt += ["--gate", "touch", "--paths", "src/app.py", "--tags", "alpha", "beta"]
    lifecycle(repo, Layout("debt", "TD", "docs/debt", "docs/tech-debt.md"), debt)

    def query(*argv: str) -> str:
        return step(repo, "snagbook", *argv)

    touching = query("debt", "touching", "src/app.py").splitlines()
    require(len(touching) == 2, "`touching` missed an entry")
    require(touching[0].startswith("TD-002  high  parser  "), "`touching` is out of order")
    require(query("debt", "touching", "docs") == "", "`touching` named an unrelated path")
    vocabulary = query("tagged")
    require("alpha  bugs 2  debt 2" in vocabulary, "`tagged` miscounted a tag in use")
    require("beta  bugs 0  debt 2" in vocabulary, "`tagged` missed a tag")
    require(len(query("tagged", "beta").splitlines()) == 2, "`tagged beta` is off")
    require(len(query("tagged", "alpha").splitlines()) == 4, "`tagged alpha` missed a register")
    require(query("tagged", "unused") == "", "`tagged` named an entry for an unused tag")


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
