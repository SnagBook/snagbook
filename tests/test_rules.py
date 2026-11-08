"""`check`: one case per rule where it fires, and the neighbours where it does not.

snagbook:fixtures: the identifiers below are sample data, not entries of any ledger.
"""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

import pytest
from conftest import Result, bug, git, write

from snagbook.check import ALL_RULES, run_checks
from snagbook.index import regenerate
from snagbook.project import Project, load_project
from snagbook.registers import EVIDENCE_LABEL, EVIDENCE_PLACEHOLDER

Run = Callable[..., Result]
# A builder lays out a repository and returns the arguments `check` needs beyond `--json`.
Builder = Callable[[Path], tuple[str, ...]]
INDEX = "docs/bug-reports.md"
ALLOWED = '[tags]\nallowed = ["parser", "ui"]\n'


class Case(NamedTuple):
    fires: tuple[Builder, ...]
    clean: tuple[Builder, ...]
    source: str


def entry(root: Path, identifier: str, status: str = "open", **fields: str) -> None:
    write(root, f"docs/bugs/{identifier}.md", bug(identifier, status, **fields))


def current(root: Path) -> None:
    """Regenerate the index from the entry files as they stand."""
    project = load_project(root)
    regenerate(project, project.ledgers["bugs"])


def checked(run: Run, *argv: str) -> tuple[int, list[str]]:
    result = run("bugs", "check", "--json", *argv)
    return result.code, [finding["rule"] for finding in json.loads(result.out)["findings"]]


def ledger(root: Path) -> tuple[str, ...]:
    entry(root, "BR-001")
    current(root)
    return ()


def merge_markers_in_frontmatter(root: Path) -> tuple[str, ...]:
    write(
        root,
        "docs/bugs/BR-001.md",
        "---\nid: BR-001\n<<<<<<< HEAD\ntitle: ours\n=======\ntitle: theirs\n>>>>>>> topic\n"
        "status: open\nseverity: low\narea: parser\nfound: 2026-01-02\n---\n",
    )
    return ()


def high_with_the_placeholder(root: Path) -> tuple[str, ...]:
    entry(root, "BR-001", severity="high", body=f"\n{EVIDENCE_LABEL} {EVIDENCE_PLACEHOLDER} —\n")
    current(root)
    return ()


def high_with_the_label_alone_on_its_line(root: Path) -> tuple[str, ...]:
    entry(root, "BR-001", severity="high", body=f"\n{EVIDENCE_LABEL}\nthe next line\n")
    current(root)
    return ()


def high_filled(root: Path) -> tuple[str, ...]:
    entry(root, "BR-001", severity="high", body=f"\n{EVIDENCE_LABEL} whether it reproduces.\n")
    current(root)
    return ()


def low_without_the_line(root: Path) -> tuple[str, ...]:
    entry(root, "BR-001", severity="low")
    current(root)
    return ()


def a_row_with_no_entry(root: Path) -> tuple[str, ...]:
    ledger(root)
    row = "| [BR-009](bugs/BR-009.md) | low | parser | lost | 2026-01-02 |\n"
    write(root, INDEX, (root / INDEX).read_text(encoding="utf-8") + row)
    return ()


def prose_in_the_header(root: Path) -> tuple[str, ...]:
    ledger(root)
    write(root, INDEX, "# Bugs\n\nNotes kept by hand.\n\n" + body_of(root))
    return ()


def body_of(root: Path) -> str:
    text = (root / INDEX).read_text(encoding="utf-8")
    return text[text.index("## ") :]


def no_index(root: Path) -> tuple[str, ...]:
    entry(root, "BR-001")
    return ()


def an_entry_changed_after_the_index(root: Path) -> tuple[str, ...]:
    ledger(root)
    entry(root, "BR-001", "fixed")
    return ()


def crlf_index_and_entries(root: Path) -> tuple[str, ...]:
    ledger(root)
    entry(root, "BR-002")
    current(root)
    for path in (root / INDEX, root / "docs/bugs/BR-001.md", root / "docs/bugs/BR-002.md"):
        path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
    return ()


def nothing_at_all(root: Path) -> tuple[str, ...]:
    return ()


def cited_from_an_entry_body(root: Path) -> tuple[str, ...]:
    entry(root, "BR-001", body="\nSame cause as BR-009.\n")
    current(root)
    return ()


def cited_from_a_deep_file(root: Path) -> tuple[str, ...]:
    ledger(root)
    write(root, "src/a/b/c/notes.md", "see BR-009\n")
    return ()


def cited_from_the_index_header(root: Path) -> tuple[str, ...]:
    ledger(root)
    write(root, INDEX, "# Bugs\n\nBR-009 was never filed.\n\n" + body_of(root))
    return ()


def cited_from_a_marked_file(root: Path) -> tuple[str, ...]:
    ledger(root)
    write(root, "notes.md", "snagbook:fixtures\nBR-009 is an example\n")
    return ()


def cited_where_it_exists(root: Path) -> tuple[str, ...]:
    ledger(root)
    write(root, "notes.md", "see BR-001\n")
    return ()


def an_unknown_tag(root: Path) -> tuple[str, ...]:
    write(root, "snagbook.toml", ALLOWED)
    entry(root, "BR-001", tags="food")
    current(root)
    return ()


def an_untagged_open_entry(root: Path) -> tuple[str, ...]:
    write(root, "snagbook.toml", ALLOWED)
    ledger(root)
    return ()


def an_untagged_fixed_entry(root: Path) -> tuple[str, ...]:
    write(root, "snagbook.toml", ALLOWED)
    entry(root, "BR-001", "fixed")
    current(root)
    return ()


def a_tagged_open_entry(root: Path) -> tuple[str, ...]:
    write(root, "snagbook.toml", ALLOWED)
    entry(root, "BR-001", tags="ui")
    current(root)
    return ()


def no_vocabulary(root: Path) -> tuple[str, ...]:
    entry(root, "BR-001", tags="food")
    entry(root, "BR-002")
    current(root)
    return ()


def deleted_on_a_branch(root: Path) -> tuple[str, ...]:
    ledger(root)
    git("add", "-A")
    git("commit", "-qm", "ledger")
    git("switch", "-qc", "topic")
    (root / "docs/bugs/BR-001.md").unlink()
    return ("--base", "main")


def kept_on_a_branch(root: Path) -> tuple[str, ...]:
    ledger(root)
    git("add", "-A")
    git("commit", "-qm", "ledger")
    git("switch", "-qc", "topic")
    entry(root, "BR-002")
    current(root)
    return ("--base", "main")


CASES: dict[str, Case] = {
    "unreadable-entry": Case(
        fires=(merge_markers_in_frontmatter,), clean=(ledger,), source="a reproduced run"
    ),
    "evidence-boundary": Case(
        fires=(high_with_the_placeholder, high_with_the_label_alone_on_its_line),
        clean=(high_filled, low_without_the_line),
        source="stated exception",
    ),
    "foreign-index-content": Case(
        fires=(a_row_with_no_entry,), clean=(prose_in_the_header,), source="a reproduced run"
    ),
    "stale-index": Case(
        fires=(no_index, an_entry_changed_after_the_index),
        clean=(ledger, crlf_index_and_entries, nothing_at_all),
        source="a real ledger",
    ),
    "dangling-mention": Case(
        fires=(cited_from_an_entry_body, cited_from_a_deep_file),
        clean=(cited_from_the_index_header, cited_from_a_marked_file, cited_where_it_exists),
        source="a real ledger",
    ),
    "entry-removed": Case(
        fires=(deleted_on_a_branch,), clean=(kept_on_a_branch,), source="a review"
    ),
    "tag-vocabulary": Case(
        fires=(an_unknown_tag, an_untagged_open_entry),
        clean=(an_untagged_fixed_entry, a_tagged_open_entry, no_vocabulary),
        source="stated exception",
    ),
}


def test_every_rule_has_a_case() -> None:
    assert (
        set(CASES)
        == set(ALL_RULES)
        == {
            "unreadable-entry",
            "evidence-boundary",
            "foreign-index-content",
            "stale-index",
            "dangling-mention",
            "entry-removed",
            "tag-vocabulary",
        }
    )
    assert len(ALL_RULES) == len(set(ALL_RULES))
    exceptions = {rule for rule, case in CASES.items() if case.source == "stated exception"}
    assert exceptions == {"evidence-boundary", "tag-vocabulary"}
    assert {case.source for case in CASES.values()} <= {
        "a real ledger",
        "a review",
        "a reproduced run",
        "stated exception",
    }


FIRES = [(rule, build) for rule, case in CASES.items() for build in case.fires]
CLEAN = [(rule, build) for rule, case in CASES.items() for build in case.clean]


@pytest.mark.parametrize(
    ("rule", "build"), FIRES, ids=[f"{rule}-{build.__name__}" for rule, build in FIRES]
)
def test_rule_fires(repo: Path, run: Run, rule: str, build: Builder) -> None:
    code, rules = checked(run, *build(repo))
    assert rule in rules
    assert code == 1


@pytest.mark.parametrize(
    ("rule", "build"), CLEAN, ids=[f"{rule}-{build.__name__}" for rule, build in CLEAN]
)
def test_neighbour_is_clean(repo: Path, run: Run, rule: str, build: Builder) -> None:
    code, rules = checked(run, *build(repo))
    assert rule not in rules
    assert (code, rules) == (0, [])


def test_the_human_format_and_the_summary(repo: Path, run: Run) -> None:
    ledger(repo)
    write(repo, "notes.md", "one\nsee BR-009\n")
    write(repo, INDEX, (repo / INDEX).read_text(encoding="utf-8") + "kept by hand\n")
    write(repo, "docs/bugs/BR-002.md", "no frontmatter\n")
    result = run("bugs", "check")
    assert result.out == (
        "docs/bugs/BR-002.md: [unreadable-entry] no `---` frontmatter block at the top of the "
        "file\n"
        "docs/bug-reports.md:31: [foreign-index-content] not written by snagbook, and `index` "
        "refuses to destroy it: 'kept by hand'\n"
        "notes.md:2: [dangling-mention] mentions BR-009, which has no entry file (referenced 1 "
        "time(s))\n"
        "bugs check: 3 finding(s)\n"
    )
    assert (result.code, result.err) == (1, "")


def test_a_users_grep_colour_hides_no_mention(repo: Path, run: Run) -> None:
    ledger(repo)
    write(repo, "notes.md", "see BR-009\n")
    git("config", "color.grep", "always")
    assert checked(run) == (1, ["dangling-mention"])


def test_a_dangling_identifier_is_one_finding_with_its_count(repo: Path, run: Run) -> None:
    ledger(repo)
    write(repo, "a.md", "see BR-009\nnothing here\nand BR-009 again\n")
    write(repo, "b.md", "BR-009 once more\n")
    result = run("bugs", "check", "--json")
    assert json.loads(result.out)["findings"] == [
        {
            "rule": "dangling-mention",
            "path": "a.md",
            "line": 1,
            "message": "mentions BR-009, which has no entry file (referenced 3 time(s))",
        }
    ]
    assert result.code == 1


def test_a_clean_ledger_says_so(repo: Path, run: Run) -> None:
    ledger(repo)
    assert run("bugs", "check") == (0, "bugs check: ok\n", "")


def test_the_json_shape(repo: Path, run: Run) -> None:
    ledger(repo)
    write(repo, "docs/bugs/BR-002.md", "---\nid: BR-002\nid: BR-002\n---\n")
    write(repo, "notes.md", "see BR-009\n")
    result = run("bugs", "check", "--json")
    assert json.loads(result.out) == {
        "ok": False,
        "findings": [
            {
                "rule": "unreadable-entry",
                "path": "docs/bugs/BR-002.md",
                "line": 3,
                "message": "duplicate key `id`",
            },
            {
                "rule": "dangling-mention",
                "path": "notes.md",
                "line": 1,
                "message": "mentions BR-009, which has no entry file (referenced 1 time(s))",
            },
        ],
    }
    assert result.out.count("\n") == 1
    assert result.code == 1
    assert run("bugs", "check", "--json").out.startswith('{"ok": false, "findings": [{"rule": ')


def test_json_says_ok_on_a_clean_ledger(repo: Path, run: Run) -> None:
    ledger(repo)
    assert run("bugs", "check", "--json") == (0, '{"ok": true, "findings": []}\n', "")


def test_stale_index_is_not_reported_while_foreign_content_stands(repo: Path, run: Run) -> None:
    a_row_with_no_entry(repo)
    entry(repo, "BR-002")
    assert checked(run) == (1, ["foreign-index-content"])


def test_stale_index_is_not_reported_while_an_entry_is_unreadable(repo: Path, run: Run) -> None:
    ledger(repo)
    write(repo, "docs/bugs/BR-001.md", bug("BR-001").replace("status: open", "status: lost"))
    assert checked(run) == (1, ["unreadable-entry"])


def test_audits_beside_the_entries_are_not_entries(repo: Path, run: Run) -> None:
    ledger(repo)
    write(repo, "docs/bugs/audits/BR-001.md", "no frontmatter, about BR-001\n")
    write(repo, "docs/bugs/audits/notes.md", "---\nbroken: [\n---\n")
    assert checked(run) == (0, [])


def test_evidence_boundary_runs_only_where_the_register_has_a_label(repo: Path) -> None:
    high_with_the_placeholder(repo)
    project = load_project(repo)
    bugs = project.ledgers["bugs"]
    unlabelled = dataclasses.replace(
        bugs, register=dataclasses.replace(bugs.register, evidence_label=None)
    )
    rules = [finding.rule for finding in run_checks(project, unlabelled, None)]
    assert "evidence-boundary" in [finding.rule for finding in run_checks(project, bugs, None)]
    assert "evidence-boundary" not in rules


def test_every_unknown_tag_is_one_finding(repo: Path, run: Run) -> None:
    write(repo, "snagbook.toml", ALLOWED)
    entry(repo, "BR-001", tags="food, ui, drink")
    current(repo)
    result = run("bugs", "check", "--json")
    messages = [finding["message"] for finding in json.loads(result.out)["findings"]]
    assert messages == [
        "tag 'food' is not in `tags.allowed`",
        "tag 'drink' is not in `tags.allowed`",
    ]


def test_check_writes_nothing(repo: Path, run: Run) -> None:
    an_entry_changed_after_the_index(repo)
    write(repo, "notes.md", "see BR-009\n")
    git("add", "-A")
    before = git("status", "--porcelain", "--untracked-files=all", "--ignored")
    assert checked(run)[0] == 1
    assert git("status", "--porcelain", "--untracked-files=all", "--ignored") == before


def test_check_on_an_empty_project_is_clean(repo: Path, run: Run) -> None:
    assert checked(run) == (0, [])
    project: Project = load_project(repo)
    assert run_checks(project, project.ledgers["bugs"], None) == []
