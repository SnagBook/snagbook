"""Fixtures every test shares: a real git repository with no outside configuration, and the CLI
called in-process so coverage counts it."""

from __future__ import annotations

import os
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any, NamedTuple

import pytest

from snagbook import cli

INDEX = "docs/bug-reports.md"


class Result(NamedTuple):
    code: int
    out: str
    err: str


Run = Callable[..., Result]


def bug(
    identifier: str,
    status: str = "open",
    *,
    severity: str = "low",
    tags: str = "",
    body: str = "",
) -> str:
    """An entry's text that parses; a void one carries no severity or area, as real ones do.
    `tags` is the inside of the list, written only when given."""
    level = "" if status == "void" else f"severity: {severity}\narea: parser\n"
    tagged = f"tags: [{tags}]\n" if tags else ""
    return (
        f"---\nid: {identifier}\ntitle: a title\nstatus: {status}\n{level}{tagged}"
        f"found: 2026-01-02\n---\n{body}"
    )


def git(*args: str) -> str:
    """Run git in the working directory and return its output; a failure fails the test."""
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout


def commit(message: str = "work", date: str | None = None) -> None:
    """Commit everything, even nothing; `date` pins both dates, so merge-base's order is known."""
    git("add", "-A")
    env = {**os.environ}
    if date:
        env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = f"{date}T00:00:00 +0000"
    subprocess.run(["git", "commit", "-qm", message, "--allow-empty"], env=env, check=True)


def write(root: Path, relative: str, text: str) -> Path:
    """Write `text` at `relative` under `root`, LF exactly, creating its directories."""
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))
    return path


def entry(
    root: Path, identifier: str, status: str = "open", directory: str = "docs/bugs", **fields: Any
) -> None:
    """An entry `bug()` writes, in `directory`."""
    write(root, f"{directory}/{identifier}.md", bug(identifier, status, **fields))


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A fresh repository on `main`, the working directory inside it. `HOME` is private and no
    global or system git config is read, so nothing on the machine running the tests reaches
    git; the identity comes from the environment."""
    home = tmp_path / "home"
    home.mkdir()
    root = tmp_path / "repo"
    root.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for role in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{role}_NAME", "Test")
        monkeypatch.setenv(f"GIT_{role}_EMAIL", "test@example.invalid")
    subprocess.run(["git", "init", "-q", "--initial-branch=main", str(root)], check=True)
    monkeypatch.chdir(root)
    return root


@pytest.fixture
def run(capsys: pytest.CaptureFixture[str]) -> Callable[..., Result]:
    """`run(*argv)` calls `cli.main` and returns its exit code with what it printed."""

    def call(*argv: str) -> Result:
        code = cli.main(list(argv))
        captured = capsys.readouterr()
        return Result(code, captured.out, captured.err)

    return call
