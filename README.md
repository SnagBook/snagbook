# snagbook

Bugs and tech debt as plain files in your repo, kept by your coding agent and folded into its next
plan.

Each entry is one Markdown file with a small frontmatter block. The index is generated from the
entry files, and a check in CI keeps the two honest. There is no server, no setup, no hook and no
dependency beyond the Python standard library. `snagbook bugs new` and `snagbook debt new` work in
any git repository and create their ledger on first use.

Two registers sit side by side. Bugs are wrong behaviour someone can observe. Tech debt is code
that works and makes every later change cost more, kept with an impact, a size, a gate that says
when it is cheapest to pay, and the paths it lives in. Both carry optional tags, so a plan can ask
what is open on its topics, and a change can ask what debt is open on the files it is about to
edit.

## Install

```text
uv tool install git+https://github.com/Nezhinskiy/snagbook
```

Python 3.11 or newer, and git. Four skills tell an agent how to keep a ledger: `file-bug` and
`close-bug` for bugs, `file-debt` for tech debt, and `fold-in`, which proposes the open entries a
plan or an edit could absorb and closes them once the user agrees. Claude Code installs them as a
plugin from a clone of this repository:

```text
claude plugin marketplace add ./
claude plugin install snagbook@snagbook
```

Any other agent copies `skills/*` into its skills directory; each skill stands alone.

## Commands

```text
snagbook bugs new TITLE --severity {high,medium,low} --area AREA
                  [--tags T ...] [--source S] [--related ID ...] [--no-fetch]
snagbook bugs check [--base REF] [--json]
snagbook bugs index
snagbook bugs renumber OLD [--no-fetch]
snagbook debt new TITLE --category CATEGORY --area AREA --impact {high,medium,low}
                  --size {XS,S,M,L,XL} --gate GATE [--source S] [--tags T ...]
                  [--blocked-by ID ...] [--paths PATH ...] [--related ID ...] [--no-fetch]
snagbook debt check [--base REF] [--json]
snagbook debt index
snagbook debt renumber OLD [--no-fetch]
snagbook debt touching PATH ... [--json]
snagbook tagged [TAG ...] [--json]
snagbook --version
```

Exit codes: 0 ok; 1 findings or unfinished work, and the text says what to run next; 2 refused,
nothing proved or written. Closing an entry has no command: the `close-bug` and `fold-in` skills
say what to edit, then run `index` and `check`.

`new` and `renumber` take a number no branch this clone can see holds, so they first run
`git fetch origin`, bounded to ten seconds; a fetch that fails is a warning, and `--no-fetch`
skips it. A list option takes several items, or is given once per item: `--paths=a --paths=b`.
An entry writes a list bare, as `[a, b]`, so an item a YAML reader would not take for one plain
string is refused, one holding a comma, a bracket or a brace among them: for such a path, name
its directory.

A new debt entry carries three body lines, **Where**, **Why it costs** and **Done when**, each
written as a `FILL:` line.

An entry's status is `open`, `partial`, `fixed` or `rejected` for a bug, and `open`, `done` or
`dropped` for debt. Either may be `void`, which retires a number and keeps only a title saying
why. An entry file is never deleted: `index` refuses to drop a row whose file is gone, and
`check --base` reports the removal.

Two queries read across the ledger. `snagbook debt touching PATH ...` prints the open debt whose
`paths` overlap the given paths, which is what to ask before editing files. `snagbook tagged TAG ...`
prints the live bugs and debt that carry any of the tags, most important first, which is what to
ask while writing a plan. Bare `snagbook tagged` prints the vocabulary: every tag in use, with a
count per register. That count covers every status, closed entries included, while
`snagbook tagged TAG` lists live entries only, so a count can be larger than the list behind it.

## What `check` reports

- `unreadable-entry`: an entry file the frontmatter grammar refuses; the message says why.
- `stale-index`: the index is not what the entry files render; `index` rewrites it.
- `foreign-index-content`: a line below the index's header that snagbook did not write, which
  `index` refuses to destroy.
- `dangling-mention`: a file names an identifier that has no entry file. A file holding the text
  `snagbook:fixtures` anywhere is sample data, and is not searched.
- `entry-removed`, with `--base`: an entry the fork point had is gone from this tree.
- `evidence-boundary`: a bug of `high` severity whose **What this evidence does not establish:**
  line is still the one `new` wrote.
- `unfilled-body-line`: an open debt entry with a `FILL:` line left.
- `dead-path`: an open debt entry naming a path that no longer exists.
- `tag-vocabulary`, where `snagbook.toml` lists the allowed tags: a tag outside the list, or a
  live entry with no tag.

## In CI

A few lines in a project's workflow, and no reusable workflow to depend on:

```yaml
- uses: actions/checkout@v4
  with:
    fetch-depth: 0
- run: pipx install git+https://github.com/Nezhinskiy/snagbook
- run: snagbook bugs check --base origin/main
- run: snagbook debt check --base origin/main
```

`fetch-depth: 0` is what lets `--base` find the fork point; it refuses a shallow clone rather than
passing it. `--base` reports any entry the fork point had and this tree has lost.

## `snagbook.toml`

Written only when a default must change, at the root of the project it configures, so several
ledgers can share a repository:

```toml
[bugs]
directory = "bugs"            # default docs/bugs
index = "bug-reports.md"      # default docs/bug-reports.md
extra_keys = ["ticket"]       # accepted in entries, kept as raw text, never validated

[debt]
directory = "debt"            # default docs/debt
index = "tech-debt.md"        # default docs/tech-debt.md
extra_keys = ["eval"]
check_paths = false           # default true; false turns `dead-path` off

[tags]
allowed = ["food", "evals"]   # once set, every live entry carries a tag from it
```

Without it the project root is the git toplevel. A directory below the root that holds a
`snagbook.toml` of its own is a project of its own: the outer one neither searches nor rewrites
its files.

## From Python

`snagbook.load_entries("debt")` returns the parsed entries of the project around the working
directory, the values of `extra_keys` included, for a project's own scripts. It is the one
public API.

## License

MIT.
