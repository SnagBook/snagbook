"""`check`: one case per rule where it fires, and the neighbours where it does not.

snagbook:fixtures: the identifiers below are sample data, not entries of any ledger.
"""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any, NamedTuple

import pytest
from conftest import DEBT_BODY, INDEX, Run, bug, commit, debt, entry, git, write

from snagbook.check import ALL_RULES, Finding, run_checks
from snagbook.index import regenerate
from snagbook.project import Project, load_project
from snagbook.registers import EVIDENCE_LABEL, EVIDENCE_PLACEHOLDER, REGISTERS

ALLOWED = '[tags]\nallowed = ["parser", "ui"]\n'
FIRES, CLEAN = True, False
# Where each rule's case came from; a rule with no entry here has no case.
SOURCES = {
    "unreadable-entry": "a reproduced run",
    "evidence-boundary": "stated exception",
    "foreign-index-content": "a reproduced run",
    "stale-index": "a real ledger",
    "dangling-mention": "a real ledger",
    "entry-removed": "a review",
    "tag-vocabulary": "stated exception",
    "unfilled-body-line": "a real ledger",
    "dead-path": "a real ledger",
}


class Row(NamedTuple):
    """One case: a rule, whether it fires, and a repository. `entries` are written under their
    own `id`, then the index unless `indexed` is false; `header` replaces its header and
    `trailer` is appended. `then` lays out what these cannot say and returns `check`'s arguments
    beyond `--json`."""

    rule: str
    fires: bool
    name: str
    entries: tuple[str, ...] = (bug("BR-001"),)
    files: tuple[tuple[str, str], ...] = ()
    config: str = ""
    indexed: bool = True
    header: str = ""
    trailer: str = ""
    then: Callable[[Path], tuple[str, ...]] | None = None
    register: str = "bugs"


LEDGER = Row("unreadable-entry", CLEAN, "a-ledger")


def current(root: Path, register: str = "bugs") -> None:
    """Regenerate the index from the entry files as they stand."""
    project = load_project(root)
    regenerate(project, project.ledgers[register])


def lay(root: Path, row: Row = LEDGER) -> tuple[str, ...]:
    """Lay `row` out under `root`; the arguments `check` needs beyond `--json`."""
    if row.config:
        write(root, "snagbook.toml", row.config)
    directory = REGISTERS[row.register].directory
    for text in row.entries:
        write(root, f"{directory}/{text.split(chr(10))[1].removeprefix('id: ')}.md", text)
    for path, text in row.files:
        write(root, path, text)
    if row.indexed:
        current(root, row.register)
    index = root / INDEX
    if row.header:
        written = index.read_text(encoding="utf-8")
        write(root, INDEX, row.header + written[written.index("## ") :])
    if row.trailer:
        write(root, INDEX, index.read_text(encoding="utf-8") + row.trailer)
    return row.then(root) if row.then else ()


def checked(run: Run, *argv: str, register: str = "bugs") -> tuple[int, list[str]]:
    result = run(register, "check", "--json", *argv)
    return result.code, [finding["rule"] for finding in json.loads(result.out)["findings"]]


def high(after_label: str) -> tuple[str, ...]:
    return (bug("BR-001", severity="high", body=f"\n{EVIDENCE_LABEL}{after_label}\n"),)


def changed_after_the_index(root: Path) -> tuple[str, ...]:
    entry(root, "BR-001", "fixed")
    return ()


def crlf_everywhere(root: Path) -> tuple[str, ...]:
    for path in (root / INDEX, root / "docs/bugs/BR-001.md", root / "docs/bugs/BR-002.md"):
        path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
    return ()


def deleted_on_a_branch(root: Path) -> tuple[str, ...]:
    commit("ledger")
    git("switch", "-qc", "topic")
    (root / "docs/bugs/BR-001.md").unlink()
    return ("--base", "main")


def kept_on_a_branch(root: Path) -> tuple[str, ...]:
    commit("ledger")
    git("switch", "-qc", "topic")
    entry(root, "BR-002")
    current(root)
    return ("--base", "main")


MARKERS = (
    "---\nid: BR-001\n<<<<<<< HEAD\ntitle: ours\n=======\ntitle: theirs\n>>>>>>> topic\n"
    "status: open\nseverity: low\narea: parser\nfound: 2026-01-02\n---\n"
)
NO_ENTRY = "| [BR-009](bugs/BR-009.md) | low | parser | lost | 2026-01-02 |\n"
HAND_HEADER = "# Bugs\n\nNotes kept by hand.\n\n"
MENTION = "see BR-009\n"
MARKED = "snagbook:fixtures\nBR-009 is an example\n"
NO_ENTRY_ROW = Row("foreign-index-content", FIRES, "a-row-with-no-entry", trailer=NO_ENTRY)
CHANGED = Row("stale-index", FIRES, "changed-after-the-index", then=changed_after_the_index)
BOTH = (bug("BR-001"), bug("BR-002"))
BODY = (bug("BR-001", body="\nSame cause as BR-009.\n"),)
NO_DEAD = "[debt]\ncheck_paths = false\n"


def unfilled(old: str, new: str) -> tuple[str, ...]:
    return (debt("TD-001", body=DEBT_BODY.replace(old, new)),)


def debt_row(rule: str, fires: bool, name: str, *entries: str, **rest: Any) -> Row:
    return Row(rule, fires, name, entries, register="debt", **rest)


ROWS = (
    LEDGER,
    Row("unreadable-entry", FIRES, "merge-markers", (MARKERS,), indexed=False),
    Row("evidence-boundary", FIRES, "placeholder", high(f" {EVIDENCE_PLACEHOLDER} —")),
    Row("evidence-boundary", FIRES, "label-alone-on-its-line", high("\nthe next line")),
    Row("evidence-boundary", CLEAN, "high-filled", high(" whether it reproduces.")),
    Row("evidence-boundary", CLEAN, "low-without-the-line", (bug("BR-001", severity="low"),)),
    NO_ENTRY_ROW,
    Row("foreign-index-content", CLEAN, "prose-in-the-header", header=HAND_HEADER),
    Row("stale-index", FIRES, "no-index", indexed=False),
    CHANGED,
    Row("stale-index", CLEAN, "a-ledger"),
    Row("stale-index", CLEAN, "crlf-index-and-entries", BOTH, then=crlf_everywhere),
    Row("stale-index", CLEAN, "nothing-at-all", (), indexed=False),
    Row("dangling-mention", FIRES, "cited-from-an-entry-body", BODY),
    Row("dangling-mention", FIRES, "cited-from-a-deep-file", files=(("src/a/b/c.md", MENTION),)),
    Row("dangling-mention", CLEAN, "index-header", header="# Bugs\n\nBR-009 was never filed.\n\n"),
    Row("dangling-mention", CLEAN, "marked-file", files=(("notes.md", MARKED),)),
    Row("dangling-mention", CLEAN, "exists", files=(("notes.md", "see BR-001\n"),)),
    Row("entry-removed", FIRES, "deleted-on-a-branch", then=deleted_on_a_branch),
    Row("entry-removed", CLEAN, "kept-on-a-branch", then=kept_on_a_branch),
    Row("tag-vocabulary", FIRES, "unknown-tag", (bug("BR-001", tags="food"),), config=ALLOWED),
    Row("tag-vocabulary", FIRES, "untagged-open-entry", config=ALLOWED),
    Row("tag-vocabulary", CLEAN, "untagged-fixed-entry", (bug("BR-001", "fixed"),), config=ALLOWED),
    Row("tag-vocabulary", CLEAN, "tagged-open-entry", (bug("BR-001", tags="ui"),), config=ALLOWED),
    Row("tag-vocabulary", CLEAN, "no-vocabulary", (bug("BR-001", tags="food"), bug("BR-002"))),
    debt_row("unfilled-body-line", FIRES, "label-missing", *unfilled("- **Where:** a\n", "")),
    debt_row("unfilled-body-line", FIRES, "label-empty", *unfilled(" b\n", "\n")),
    debt_row("unfilled-body-line", FIRES, "fill-placeholder", *unfilled(" c\n", " FILL: c\n")),
    debt_row("unfilled-body-line", FIRES, "fill-after-a-word", *unfilled(" c\n", " c FILL: d\n")),
    debt_row("unfilled-body-line", CLEAN, "done-entry", debt("TD-001", "done", body="")),
    debt_row("unfilled-body-line", CLEAN, "filled", debt("TD-001")),
    debt_row("dead-path", FIRES, "missing-file", debt("TD-001", paths="src/gone.py")),
    debt_row("dead-path", FIRES, "missing-directory", debt("TD-001", paths="src/gone")),
    debt_row("dead-path", FIRES, "outside-the-root", debt("TD-001", paths="../elsewhere.md")),
    debt_row("dead-path", CLEAN, "done-entry", debt("TD-001", "done", paths="src/gone.py")),
    debt_row(
        "dead-path",
        CLEAN,
        "exists",
        debt("TD-001", paths="src/b.py, src"),
        files=(("src/b.py", ""),),
    ),
    debt_row("dead-path", CLEAN, "switched-off", debt("TD-001", paths="gone"), config=NO_DEAD),
)


def test_every_rule_has_a_case() -> None:
    assert set(SOURCES) == set(ALL_RULES)
    assert {row.rule for row in ROWS if row.fires} == set(ALL_RULES)
    assert {row.rule for row in ROWS if not row.fires} == set(ALL_RULES)
    assert len(ALL_RULES) == len(set(ALL_RULES))
    exceptions = {rule for rule, source in SOURCES.items() if source == "stated exception"}
    assert exceptions == {"evidence-boundary", "tag-vocabulary"}
    assert set(SOURCES.values()) <= {
        "a real ledger",
        "a review",
        "a reproduced run",
        "stated exception",
    }


def test_a_finding_refuses_a_rule_outside_the_list() -> None:
    with pytest.raises(ValueError, match="brand-new-rule"):
        Finding("brand-new-rule", "a/path.md", None, "a message")


@pytest.mark.parametrize("row", ROWS, ids=lambda row: f"{row.rule}-{row.name}")
def test_a_row(repo: Path, run: Run, row: Row) -> None:
    code, rules = checked(run, *lay(repo, row), register=row.register)
    if row.fires:
        assert row.rule in rules
        assert code == 1
    else:
        assert row.rule not in rules
        assert (code, rules) == (0, [])


def test_check_paths_false_says_on_every_run_that_dead_path_is_off(repo: Path, run: Run) -> None:
    write(repo, "snagbook.toml", NO_DEAD)
    notice = "snagbook: `dead-path` is off: `check_paths = false`\n"
    assert run("debt", "check") == (0, "debt check: ok\n", notice)
    assert run("debt", "check", "--json") == (0, '{"ok": true, "findings": []}\n', notice)
    assert "dead-path" not in run("bugs", "check").err


def test_the_human_format_and_the_summary(repo: Path, run: Run) -> None:
    lay(repo)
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
    lay(repo)
    write(repo, "notes.md", "see BR-009\n")
    git("config", "color.grep", "always")
    assert checked(run) == (1, ["dangling-mention"])


def test_a_dangling_identifier_is_one_finding_with_its_count(repo: Path, run: Run) -> None:
    lay(repo)
    write(repo, "a.md", "see BR-009\nnothing here\nand BR-009 again\n")
    write(repo, "b.md", "BR-009 once more\n")
    result = run("bugs", "check", "--json")
    message = "mentions BR-009, which has no entry file (referenced 3 time(s))"
    assert json.loads(result.out)["findings"] == [
        {"rule": "dangling-mention", "path": "a.md", "line": 1, "message": message}
    ]
    assert result.code == 1


def test_the_json_shape(repo: Path, run: Run) -> None:
    lay(repo)
    write(repo, "docs/bugs/BR-002.md", "---\nid: BR-002\nid: BR-002\n---\n")
    write(repo, "notes.md", "see BR-009\n")
    result = run("bugs", "check", "--json")
    dangling = "mentions BR-009, which has no entry file (referenced 1 time(s))"
    assert json.loads(result.out) == {
        "ok": False,
        "findings": [
            {
                "rule": "unreadable-entry",
                "path": "docs/bugs/BR-002.md",
                "line": 3,
                "message": "duplicate key `id`",
            },
            {"rule": "dangling-mention", "path": "notes.md", "line": 1, "message": dangling},
        ],
    }
    assert result.out.count("\n") == 1
    assert result.code == 1
    assert run("bugs", "check", "--json").out.startswith('{"ok": false, "findings": [{"rule": ')


@pytest.mark.parametrize(
    ("flags", "printed"),
    [((), "bugs check: ok\n"), (("--json",), '{"ok": true, "findings": []}\n')],
)
def test_a_clean_ledger_says_so(repo: Path, run: Run, flags: tuple[str, ...], printed: str) -> None:
    lay(repo)
    assert run("bugs", "check", *flags) == (0, printed, "")


def test_stale_index_is_not_reported_while_foreign_content_stands(repo: Path, run: Run) -> None:
    lay(repo, NO_ENTRY_ROW)
    entry(repo, "BR-002")
    assert checked(run) == (1, ["foreign-index-content"])


def test_stale_index_is_not_reported_while_an_entry_is_unreadable(repo: Path, run: Run) -> None:
    lay(repo)
    write(repo, "docs/bugs/BR-001.md", bug("BR-001").replace("status: open", "status: lost"))
    assert checked(run) == (1, ["unreadable-entry"])


def test_audits_beside_the_entries_are_not_entries(repo: Path, run: Run) -> None:
    lay(repo)
    write(repo, "docs/bugs/audits/BR-001.md", "no frontmatter, about BR-001\n")
    write(repo, "docs/bugs/audits/notes.md", "---\nbroken: [\n---\n")
    assert checked(run) == (0, [])


def test_evidence_boundary_runs_only_where_the_register_has_a_label(repo: Path) -> None:
    lay(repo, ROWS[2])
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
    lay(repo, CHANGED)
    write(repo, "notes.md", "see BR-009\n")
    git("add", "-A")
    before = git("status", "--porcelain", "--untracked-files=all", "--ignored")
    assert checked(run)[0] == 1
    assert git("status", "--porcelain", "--untracked-files=all", "--ignored") == before


def test_check_on_an_empty_project_is_clean(repo: Path, run: Run) -> None:
    assert checked(run) == (0, [])
    project: Project = load_project(repo)
    assert run_checks(project, project.ledgers["bugs"], None) == []
