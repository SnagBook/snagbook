"""`new`: a number no visible branch holds, the entry through the one write path, then the index.

snagbook:fixtures: the identifiers below are sample data, not entries of any ledger.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

import conftest
import pytest
from conftest import Patch, Run, bug, commit, git, refused, tree, write

from snagbook import project
from snagbook import write as writer
from snagbook.project import GitTimeout, load_entries, load_project

Layout = Callable[[Path], tuple[str, ...]]


def new(run: Run, *flags: str, title: str = "a title") -> conftest.Result:
    return run("bugs", "new", title, "--severity", "low", "--area", "parser", *flags)


def on_branch(name: str, *paths: str) -> None:
    """Commit an entry at each path on a new branch `name`, then go back to `main`."""
    git("switch", "-qc", name)
    for path in paths:
        write(Path.cwd(), path, bug(Path(path).stem))
    commit(name)
    git("switch", "-q", "main")


def test_the_first_new_creates_the_ledger_and_check_is_clean(repo: Path, run: Run) -> None:
    write(repo, "README.md", "a project\n")
    commit()
    assert new(run) == (0, "docs/bugs/BR-001.md\n", "")
    assert (repo / "docs/bug-reports.md").read_text().startswith(conftest.HEADER + "## Open (1)\n")
    assert run("bugs", "check") == (0, "bugs check: ok\n", "")


def test_new_works_with_no_commits(repo: Path, run: Run) -> None:
    assert new(run) == (0, "docs/bugs/BR-001.md\n", "")
    assert new(run).out == "docs/bugs/BR-002.md\n"
    assert run("bugs", "check").code == 0


def test_new_works_on_a_detached_head(repo: Path, run: Run) -> None:
    commit("root")
    git("switch", "-q", "--detach")
    assert new(run) == (0, "docs/bugs/BR-001.md\n", "")
    assert run("bugs", "check").code == 0


def test_a_file_on_another_local_branch_is_passed(repo: Path, run: Run) -> None:
    commit("root")
    on_branch("other", "docs/bugs/BR-004.md")
    assert new(run).out == "docs/bugs/BR-005.md\n"


def test_the_directory_counts_with_the_history(repo: Path, run: Run) -> None:
    write(repo, "docs/bugs/BR-007.md", bug("BR-007"))
    assert new(run).out == "docs/bugs/BR-008.md\n"


def bare_origin(repo: Path, *paths: str) -> None:
    """A real bare `origin` holding `main`, and a branch `far` with an entry at each path that
    this clone has not fetched."""
    commit("root")
    origin = repo.parent / "origin.git"
    git("init", "-q", "--bare", str(origin))
    git("remote", "add", "origin", str(origin))
    git("push", "-q", "origin", "main")
    other = repo.parent / "other"
    git("clone", "-q", str(origin), str(other))
    for path in paths:
        write(other, path, bug(Path(path).stem))
    for args in (("switch", "-qc", "far"), ("add", "-A"), ("commit", "-qm", "far")):
        git("-C", str(other), *args)
    git("-C", str(other), "push", "-q", "origin", "far")


@pytest.mark.parametrize(
    ("flags", "printed"),
    [((), "docs/bugs/BR-008.md\n"), (("--no-fetch",), "docs/bugs/BR-001.md\n")],
)
def test_a_branch_only_on_origin_counts_unless_fetch_is_off(
    repo: Path, run: Run, flags: tuple[str, ...], printed: str
) -> None:
    bare_origin(repo, "docs/bugs/BR-007.md")
    assert new(run, *flags) == (0, printed, "")


def test_a_hand_rename_on_another_branch_is_passed(repo: Path, run: Run) -> None:
    # Rename detection would report BR-009 as `R` and hide it behind BR-003.
    commit("root")
    on_branch("other", "docs/bugs/BR-003.md")
    git("switch", "-q", "other")
    git("mv", "docs/bugs/BR-003.md", "docs/bugs/BR-009.md")
    write(repo, "docs/bugs/BR-009.md", bug("BR-009"))
    commit("renamed by hand")
    git("switch", "-q", "main")
    assert new(run).out == "docs/bugs/BR-010.md\n"


def test_an_entry_added_only_in_a_merge_commit_is_passed(repo: Path, run: Run) -> None:
    commit("root")
    git("switch", "-qc", "side")
    write(repo, "side.md", "side\n")
    commit("side")
    git("switch", "-qc", "joined", "main")
    write(repo, "joined.md", "joined\n")
    commit("joined")
    git("merge", "-q", "--no-ff", "--no-commit", "side")
    write(repo, "docs/bugs/BR-006.md", bug("BR-006"))
    commit("merged, with an entry")
    git("switch", "-q", "main")
    assert new(run).out == "docs/bugs/BR-007.md\n"


@pytest.mark.parametrize(
    ("config", "paths", "printed"),
    [
        (("sub/snagbook.toml", ""), ("sub/docs/bugs/BR-004.md",), "docs/bugs/BR-005.md"),
        (
            ("snagbook.toml", '[bugs]\ndirectory = "docs/ошибки"\n'),
            ("docs/ошибки/BR-004.md",),
            "docs/ошибки/BR-005.md",
        ),
        pytest.param(
            ("sub/snagbook.toml", '[bugs]\ndirectory = ":(top)bugs"\n'),
            ("sub/:(top)bugs/BR-004.md", "bugs/BR-008.md"),
            ":(top)bugs/BR-005.md",
            marks=conftest.POSIX_ONLY,
        ),
    ],
    ids=["subproject", "non-ascii-directory", "pathspec-magic-read-literally"],
)
def test_the_history_is_read_from_the_project_and_its_directory(
    repo: Path, run: Run, config: tuple[str, str], paths: tuple[str, ...], printed: str
) -> None:
    write(repo, *config)
    commit("root")
    on_branch("other", *paths)
    os.chdir(repo / Path(config[0]).parent)
    assert new(run).out == f"{printed}\n"
    assert (Path.cwd() / printed).is_file()


def test_an_entry_added_in_the_root_commit_is_passed_under_a_users_show_root(
    repo: Path, run: Run
) -> None:
    git("config", "log.showRoot", "false")
    write(repo, "docs/bugs/BR-004.md", bug("BR-004"))
    commit("root")
    git("rm", "-q", "docs/bugs/BR-004.md")
    commit("removed")
    assert new(run).out == "docs/bugs/BR-005.md\n"


def test_only_names_directly_under_the_directory_count(repo: Path, run: Run) -> None:
    commit("root")
    on_branch("other", "docs/bugs/audits/BR-900.md", "docs/bugs/BR-02.md", "docs/BR-800.md")
    write(repo, "docs/bugs/audits/BR-901.md", "an audit\n")
    assert new(run).out == "docs/bugs/BR-001.md\n"


def test_no_origin_gives_no_warning(repo: Path, run: Run) -> None:
    commit("root")
    assert new(run).err == ""


@pytest.mark.skipif(os.name == "nt", reason="the `ext::` transport runs a POSIX `sleep`")
def test_a_hung_remote_times_out_and_files(repo: Path, run: Run, monkeypatch: Patch) -> None:
    # Without `protocol.ext.allow`, git refuses the transport at once and nothing hangs.
    git("config", "protocol.ext.allow", "always")
    git("remote", "add", "origin", "ext::sleep 30")
    monkeypatch.setattr(writer, "FETCH_TIMEOUT", 1)
    before = sleepers()
    started = time.monotonic()
    try:
        result = new(run)
    finally:
        for pid in sleepers() - before:
            os.kill(pid, 9)
    assert time.monotonic() - started < 10
    assert (result.code, result.out) == (0, "docs/bugs/BR-001.md\n")
    assert "`git fetch origin` timed out after 1 s" in result.err


def sleepers() -> set[int]:
    """git's `remote-ext` helpers for this transport and their children: the two processes that
    outlive the killed fetch."""
    listed = subprocess.run(
        ["ps", "-A", "-o", "pid=", "-o", "ppid=", "-o", "args="], capture_output=True, check=True
    )
    rows = [line.split(None, 2) for line in listed.stdout.decode().splitlines()]
    rows = [row for row in rows if len(row) == 3]
    helpers = {row[0] for row in rows if row[2].endswith("remote-ext origin sleep 30")}
    return {int(row[0]) for row in rows if row[0] in helpers or row[1] in helpers}


@pytest.mark.parametrize(("hang", "how"), [(False, "failed"), (True, "timed out after 10 s")])
def test_a_fetch_that_does_not_finish_warns_and_files(
    repo: Path, run: Run, monkeypatch: Patch, hang: bool, how: str
) -> None:
    # The same handler on every platform: the hung transport above is POSIX only.
    git("remote", "add", "origin", str(repo.parent / "missing.git"))
    real = project.git

    def hung(root: Path, *args: str, timeout: float = 30) -> subprocess.CompletedProcess[str]:
        if hang and "fetch" in args:
            raise GitTimeout(f"timed out after {timeout:g} s")
        return real(root, *args, timeout=timeout)

    monkeypatch.setattr(writer, "git", hung)
    assert new(run) == (
        0,
        "docs/bugs/BR-001.md\n",
        f"snagbook: warning: `git fetch origin` {how}, so numbers on origin's branches were "
        "not counted\n",
    )


@pytest.mark.parametrize("failure", ["exit", "timeout"])
def test_a_failed_history_read_warns_and_counts_the_directory(
    repo: Path, run: Run, monkeypatch: Patch, failure: str
) -> None:
    commit("root")
    on_branch("other", "docs/bugs/BR-009.md")
    write(repo, "docs/bugs/BR-003.md", bug("BR-003"))
    real = project.git

    def broken(root: Path, *args: str, timeout: float = 30) -> subprocess.CompletedProcess[str]:
        if "log" not in args:
            return real(root, *args, timeout=timeout)
        if failure == "timeout":
            raise GitTimeout("timed out")
        return subprocess.CompletedProcess(["git"], 128, "", "fatal: broken\n")

    monkeypatch.setattr(writer, "git", broken)
    result = new(run)
    assert (result.code, result.out) == (0, "docs/bugs/BR-004.md\n")
    assert "entries on other refs were not counted" in result.err


def test_debt_new_scaffolds_fill_lines_extras_and_check_fires_until_filled(
    repo: Path, run: Run
) -> None:
    write(repo, "snagbook.toml", '[debt]\nextra_keys = ["ticket"]\n')
    required = ("--category", "c", "--area", "a", "--impact", "high", "--size", "M", "--gate", "g")
    listed = ("--paths", "snagbook.toml", "--blocked-by", "BR-001")
    assert run("debt", "new", "a debt", *required, *listed).out == "docs/debt/TD-001.md\n"
    path = repo / "docs/debt/TD-001.md"
    text = path.read_text(encoding="utf-8")
    assert "impact: high\nsize: M\ngate: g\nblocked_by: [BR-001]\npaths: [snagbook.toml]\n" in text
    assert "related:\nticket:\n---\n" in text
    assert "- **Where:** FILL: …\n- **Why it costs:** FILL: …\n- **Done when:** FILL: …\n" in text
    result = run("debt", "check")
    assert result.out.count("[unfilled-body-line]") == 1
    assert result.code == 1
    path.write_text(text.replace("FILL: …", "filled"), encoding="utf-8")
    assert run("debt", "check") == (0, "debt check: ok\n", "")


def test_a_declared_extra_key_gets_a_bare_line(repo: Path, run: Run) -> None:
    write(repo, "snagbook.toml", '[bugs]\nextra_keys = ["ticket"]\n')
    assert new(run).code == 0
    assert "related:\nticket:\n---\n" in (repo / "docs/bugs/BR-001.md").read_text()
    assert run("bugs", "check").code == 0


def test_tags_source_and_related_are_written(repo: Path, run: Run) -> None:
    write(repo, "snagbook.toml", '[tags]\nallowed = ["food", "ui"]\n')
    write(repo, "docs/bugs/BR-001.md", bug("BR-001", tags="ui"))
    run("bugs", "index")
    flags = ("--tags", "food", "ui", "--source", "a review", "--related", "BR-001")
    assert new(run, *flags).out == "docs/bugs/BR-002.md\n"
    text = (repo / "docs/bugs/BR-002.md").read_text()
    assert "tags: [food, ui]\n" in text
    assert "source: a review\n" in text
    assert "related: [BR-001]\n" in text
    assert run("bugs", "check").code == 0


def symlink_named_like_an_entry(root: Path) -> tuple[str, ...]:
    write(root, "elsewhere/BR-002.md", bug("BR-002"))
    (root / "docs/bugs").mkdir(parents=True)
    os.symlink(root / "elsewhere/BR-002.md", root / "docs/bugs/BR-002.md")
    return ()


def directory_named_like_an_entry(root: Path) -> tuple[str, ...]:
    (root / "docs/bugs/BR-002.md").mkdir(parents=True)
    return ()


def written(*pairs: tuple[str, str], flags: tuple[str, ...] = ()) -> Layout:
    def layout(root: Path) -> tuple[str, ...]:
        for path, text in pairs:
            write(root, path, text)
        return flags

    return layout


FOREIGN = "# Bugs\n\n## Open (1)\n\n| [BR-009](bugs/BR-009.md) |\n"
TAGS = '[tags]\nallowed = ["food"]\n'


@pytest.mark.parametrize(
    ("layout", "title", "said"),
    [
        (
            written(("snagbook.toml", TAGS), flags=("--tags", "evals")),
            "t",
            "'evals' is not in `tags",
        ),
        (written(("docs/bugs/BR-001.md", "x\n")), "t", "docs/bugs/BR-001.md: no `---`"),
        (symlink_named_like_an_entry, "t", "docs/bugs/BR-002.md"),
        (directory_named_like_an_entry, "t", "docs/bugs/BR-002.md: is not a regular file"),
        (written(("docs/bug-reports.md", FOREIGN)), "t", "not written by snagbook"),
        (written(), "a title\nsource: injected", "one line"),
        (written(), "a title\u2028source: injected", "one line"),
        (written(flags=("--tags", "Food")), "t", "`tags` holds 'Food'"),
        (written(flags=("--related", "X-1")), "t", "`related` holds 'X-1'"),
    ],
)
def test_refused_with_nothing_written(
    repo: Path, run: Run, layout: Layout, title: str, said: str
) -> None:
    flags = layout(repo)
    before = tree(repo)
    refused(new(run, *flags, title=title), said)
    assert tree(repo) == before


def test_an_area_holding_a_control_character_is_refused(repo: Path, run: Run) -> None:
    result = run("bugs", "new", "a title", "--severity", "low", "--area", "a\tb")
    refused(result, "`--area` must be one line with no control characters")
    assert not (repo / "docs").exists()


@pytest.mark.parametrize(
    "title",
    [
        "a | pipe",
        "a back\\slash\\",
        '"quoted" at the start',
        "`ticked` and a `tick`",
        "key: value",
        "an em — dash",
        '| all: \\ " ` — at once',
    ],
)
def test_a_title_survives_the_round_trip(repo: Path, run: Run, title: str) -> None:
    assert new(run, title=title).code == 0
    assert run("bugs", "check").code == 0
    loaded = load_project(repo)
    (entry,) = load_entries(loaded, loaded.ledgers["bugs"])
    assert entry.title == title
    cell = title.replace("\\", "\\\\").replace("|", "\\|")
    assert f"| [BR-001](bugs/BR-001.md) | low | parser | {cell} |" in (
        repo / "docs/bug-reports.md"
    ).read_text(encoding="utf-8")


def test_an_index_write_failure_says_to_run_index_and_keeps_the_warning(
    repo: Path, run: Run, monkeypatch: Patch
) -> None:
    git("remote", "add", "origin", str(repo.parent / "missing.git"))
    conftest.refuse_index_writes(monkeypatch)
    result = new(run)
    assert result.code == 1
    assert result.err == (
        "snagbook: filed docs/bugs/BR-001.md, but docs/bug-reports.md could not be written "
        "(Permission denied); run `snagbook bugs index`, not `new` again, which would file it "
        "twice; `git fetch origin` failed, so numbers on origin's branches were not counted\n"
    )
    assert (repo / "docs/bugs/BR-001.md").is_file()


def test_a_number_taken_while_filing_takes_the_next(
    repo: Path, run: Run, monkeypatch: Patch
) -> None:
    taken = bug("BR-001").replace("a title", "filed by a parallel run")
    conftest.race_for(monkeypatch, "docs/bugs/BR-001.md", taken)
    assert new(run).out == "docs/bugs/BR-002.md\n"
    assert (repo / "docs/bugs/BR-001.md").read_text() == taken


def test_two_parallel_runs_take_distinct_numbers(repo: Path) -> None:
    code = (
        "import sys; from snagbook.cli import main; "
        "sys.exit(main(['bugs', 'new', 'a title', '--severity', 'low', '--area', 'parser']))"
    )
    printed = []
    for _ in range(10):
        runs = [
            subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True)
            for _ in range(2)
        ]
        for process in runs:
            out, _ = process.communicate(timeout=60)
            assert process.returncode == 0
            printed.append(out)
    assert sorted(printed) == [f"docs/bugs/BR-{number:03d}.md\n" for number in range(1, 21)]
