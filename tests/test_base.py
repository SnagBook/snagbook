"""`check --base`: an entry present at any fork point with the base and gone from the tree.

snagbook:fixtures: the identifiers below are sample data, not entries of any ledger.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest
from conftest import Result, bug, git, write

Run = Callable[..., Result]


def entry(root: Path, identifier: str, directory: str = "docs/bugs") -> None:
    write(root, f"{directory}/{identifier}.md", bug(identifier))


def commit(message: str, date: str | None = None) -> None:
    """Commit everything; `date` pins both dates, so merge-base's order is known."""
    git("add", "-A")
    env = {**os.environ}
    if date:
        env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = f"{date}T00:00:00 +0000"
    subprocess.run(["git", "commit", "-qm", message, "--allow-empty"], env=env, check=True)


def removed(run: Run, base: str = "main") -> tuple[int, list[str]]:
    """The exit code and the paths `entry-removed` names."""
    result = run("bugs", "check", "--json", "--base", base)
    findings = json.loads(result.out)["findings"]
    return result.code, [item["path"] for item in findings if item["rule"] == "entry-removed"]


def on_a_branch(repo: Path, *identifiers: str) -> None:
    """Commit the entries on `main`, then start `topic` from it."""
    for identifier in identifiers:
        entry(repo, identifier)
    commit("entries")
    git("switch", "-qc", "topic")


def test_an_entry_deleted_on_a_branch_fires(repo: Path, run: Run) -> None:
    on_a_branch(repo, "BR-001", "BR-002")
    (repo / "docs/bugs/BR-001.md").unlink()
    assert removed(run) == (1, ["docs/bugs/BR-001.md"])


def test_a_deleted_ledger_is_one_finding_per_entry(repo: Path, run: Run) -> None:
    on_a_branch(repo, "BR-001", "BR-002", "BR-003")
    shutil.rmtree(repo / "docs")
    assert removed(run) == (
        1,
        ["docs/bugs/BR-001.md", "docs/bugs/BR-002.md", "docs/bugs/BR-003.md"],
    )


def test_an_entry_filed_on_the_base_after_the_fork_does_not_fire(repo: Path, run: Run) -> None:
    on_a_branch(repo, "BR-001")
    git("switch", "-q", "main")
    entry(repo, "BR-002")
    commit("filed on the base")
    git("switch", "-q", "topic")
    run("bugs", "index")
    assert not (repo / "docs/bugs/BR-002.md").exists()
    assert removed(run) == (0, [])


def test_an_added_entry_does_not_fire(repo: Path, run: Run) -> None:
    on_a_branch(repo, "BR-001")
    entry(repo, "BR-002")
    run("bugs", "index")
    assert removed(run) == (0, [])


def test_every_fork_point_of_a_criss_cross_history_is_read(repo: Path, run: Run) -> None:
    # B1 is newer than A1, so a single merge base is B1, which never held the entry.
    commit("root", "2026-01-01")
    git("switch", "-qc", "a")
    entry(repo, "BR-001")
    commit("A1 files the entry", "2026-01-02")
    git("switch", "-q", "main")
    write(repo, "other.md", "x\n")
    commit("B1", "2026-01-03")
    git("switch", "-qc", "b")
    git("merge", "-q", "--no-ff", "-m", "B2 merges A1", "a")
    git("switch", "-q", "a")
    git("merge", "-q", "--no-ff", "-m", "A2 merges B1", "main")
    git("switch", "-q", "b")
    (repo / "docs/bugs/BR-001.md").unlink()
    commit("B3 deletes the entry", "2026-01-06")
    forks = git("merge-base", "--all", "a", "HEAD").split()
    assert len(forks) == 2
    assert git("merge-base", "a", "HEAD").strip() == git("rev-parse", "main").strip()
    assert removed(run, "a") == (1, ["docs/bugs/BR-001.md"])


def test_a_rename_in_case_alone_fires_by_exact_listing(repo: Path, run: Run) -> None:
    on_a_branch(repo, "BR-001")
    (repo / "docs/bugs/BR-001.md").rename(repo / "docs/bugs/br-001.md")
    assert removed(run) == (1, ["docs/bugs/BR-001.md"])


def test_a_subproject_names_its_entries_from_its_own_root(repo: Path, run: Run) -> None:
    write(repo, "sub/snagbook.toml", "")
    entry(repo, "BR-001", "sub/docs/bugs")
    entry(repo, "BR-001")
    commit("two projects")
    git("switch", "-qc", "topic")
    (repo / "sub/docs/bugs/BR-001.md").unlink()
    os.chdir(repo / "sub")
    assert removed(run) == (1, ["docs/bugs/BR-001.md"])


@pytest.mark.parametrize("spelling", ["./bugs", "bugs/", "bugs/."])
def test_a_directory_spelled_otherwise_still_finds_the_deletion(
    repo: Path, run: Run, spelling: str
) -> None:
    write(repo, "snagbook.toml", f'[bugs]\ndirectory = "{spelling}"\n')
    entry(repo, "BR-001", "bugs")
    commit("entry")
    git("switch", "-qc", "topic")
    (repo / "bugs/BR-001.md").unlink()
    assert removed(run) == (1, ["bugs/BR-001.md"])


@pytest.mark.skipif(os.name == "nt", reason="Windows names cannot hold a colon")
def test_a_directory_spelled_as_pathspec_magic_is_read_literally(repo: Path, run: Run) -> None:
    # Read as magic, `:(top)bugs` would list the repository top's `bugs`, not this project's.
    write(repo, "sub/snagbook.toml", '[bugs]\ndirectory = ":(top)bugs"\n')
    entry(repo, "BR-001", "bugs")
    entry(repo, "BR-003", "sub/:(top)bugs")
    commit("two ledgers")
    git("switch", "-qc", "topic")
    (repo / "sub/:(top)bugs/BR-003.md").unlink()
    os.chdir(repo / "sub")
    assert removed(run) == (1, [":(top)bugs/BR-003.md"])


def test_only_entry_names_directly_under_the_directory_count(repo: Path, run: Run) -> None:
    entry(repo, "BR-001")
    run("bugs", "index")
    write(repo, "docs/bugs/audits/BR-002.md", "an audit\n")
    write(repo, "docs/bugs/notes.md", "notes\n")
    write(repo, "docs/bugs/BR-03.md", "too few digits\n")
    commit("ledger")
    git("switch", "-qc", "topic")
    shutil.rmtree(repo / "docs/bugs/audits")
    for name in ("notes.md", "BR-03.md"):
        (repo / "docs/bugs" / name).unlink()
    assert removed(run) == (0, [])


@pytest.mark.parametrize("link", ["docs/bugs", "docs"])
def test_a_fork_ledger_behind_a_symlink_is_refused(repo: Path, run: Run, link: str) -> None:
    # The link exists only in the fork's tree, written as git stores one: no filesystem link.
    target = subprocess.run(
        ["git", "hash-object", "-w", "--stdin"],
        input="elsewhere",
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    git("update-index", "--add", "--cacheinfo", f"120000,{target},{link}")
    git("commit", "-qm", "ledger behind a link")
    git("switch", "-qc", "topic")
    git("rm", "-q", "--cached", link)
    entry(repo, "BR-001")
    result = run("bugs", "check", "--base", "main")
    assert result.code == 2
    assert f"'{link}' is a symlink" in result.err
    assert result.out == ""


def test_a_fork_with_no_ledger_passes(repo: Path, run: Run) -> None:
    write(repo, "README.md", "x\n")
    commit("no ledger")
    git("switch", "-qc", "topic")
    entry(repo, "BR-001")
    run("bugs", "index")
    assert removed(run) == (0, [])


def test_a_failing_listing_is_a_refusal_never_green(repo: Path, run: Run) -> None:
    entry(repo, "BR-001")
    commit("entry")
    tree = git("rev-parse", "HEAD:docs/bugs").strip()
    loose = repo / ".git" / "objects" / tree[:2] / tree[2:]
    loose.chmod(0o644)
    loose.unlink()
    result = run("bugs", "check", "--base", "main")
    assert result.code == 2
    assert "ls-tree" in result.err
    assert result.out == ""


def refused(run: Run, base: str) -> Result:
    result = run("bugs", "check", f"--base={base}")
    assert result.code == 2
    assert "fetch-depth: 0" in result.err
    assert result.out == ""
    return result


# `--octopus` is the case: `merge-base --all --octopus HEAD` answers HEAD itself, exit 0, so the
# tree would be compared with itself and pass.
@pytest.mark.parametrize("base", ["-x", "--octopus"])
def test_a_base_that_looks_like_an_option_is_refused(repo: Path, run: Run, base: str) -> None:
    entry(repo, "BR-001")
    commit("root")
    (repo / "docs/bugs/BR-001.md").unlink()
    refused(run, base)


def test_an_unknown_base_is_refused(repo: Path, run: Run) -> None:
    commit("root")
    refused(run, "no-such-ref")


def test_a_base_with_no_common_history_is_refused(repo: Path, run: Run) -> None:
    commit("root")
    git("switch", "-q", "--orphan", "other")
    commit("unrelated")
    refused(run, "main")


def test_a_shallow_clone_is_refused(repo: Path, run: Run, tmp_path: Path) -> None:
    entry(repo, "BR-001")
    commit("one")
    commit("two")
    clone = tmp_path / "clone"
    git("clone", "-q", "--depth", "1", repo.as_uri(), str(clone))
    os.chdir(clone)
    refused(run, "origin/main")


def test_no_commits_is_a_refusal_with_no_git_error(repo: Path, run: Run) -> None:
    entry(repo, "BR-001")
    result = refused(run, "main")
    assert "fatal" not in result.err


def test_a_detached_head_is_checked(repo: Path, run: Run) -> None:
    entry(repo, "BR-001")
    run("bugs", "index")
    commit("entry")
    git("switch", "-q", "--detach", "HEAD")
    result = run("bugs", "check", "--base", "main")
    assert result == (0, "bugs check: ok\n", "")
