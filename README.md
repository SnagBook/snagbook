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
what is open on its topics, and a change can ask what is open on the files it is about to edit.

## Install

While the repository is private, install the command with

```text
uv tool install git+ssh://git@github.com/Nezhinskiy/snagbook
```

Python 3.11 or newer. Four skills tell an agent how to keep a ledger: `file-bug` and `close-bug`
for bugs, `file-debt` for tech debt, and `fold-in`, which proposes the open entries a plan or an
edit could absorb and closes them once the user agrees. Claude Code installs them as a plugin from a clone of this repository:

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

A new debt entry carries three body lines, **Where**, **Why it costs** and **Done when**, each
written as a `FILL:` line; `debt check` reports an `unfilled-body-line` until they are filled, and
a `dead-path` when a path the entry names no longer exists.

Two queries read across the ledger. `snagbook debt touching PATH ...` prints the open debt whose
`paths` overlap the given paths, which is what to ask before editing files. `snagbook tagged TAG ...`
prints the live bugs and debt that carry any of the tags, most important first, which is what to
ask while writing a plan. Bare `snagbook tagged` prints the vocabulary: every tag in use, with a
count per register. That count covers every status, closed entries included, while
`snagbook tagged TAG` lists live entries only, so a count can be larger than the list behind it.

## In CI

A few lines in a project's workflow, and no reusable workflow to depend on:

```yaml
- uses: actions/checkout@v4
  with:
    fetch-depth: 0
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

[tags]
allowed = ["food", "evals"]   # optional shared vocabulary
```

Without it the project root is the git toplevel; the bug ledger lives in `docs/bugs/` with its index
at `docs/bug-reports.md`, and the debt ledger in `docs/debt/` with its index at `docs/tech-debt.md`.

## Coming from an older ledger

Compatibility runs one way, and differs per register.

- **Bugs.** Entries written by the previous tool are read unchanged.
- **Debt.** Entries need their extra keys declared in `extra_keys`, and may
  need a migration. No promise is made about the old index text.
- **The other way.** The previous tool refuses an entry holding `tags`, and `new` writes that line,
  so a repository swaps its CI in the same change as its first `new`.

## License

MIT.
