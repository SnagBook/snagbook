# snagbook

[![ci](https://github.com/SnagBook/snagbook/actions/workflows/ci.yml/badge.svg)](https://github.com/SnagBook/snagbook/actions/workflows/ci.yml)
[![license: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)
[![runs on: Linux · macOS · Windows](https://img.shields.io/badge/runs%20on-Linux%20%C2%B7%20macOS%20%C2%B7%20Windows-blue.svg)](#does-it-work-on-windows)
[![coding agents: any (Agent Skills)](https://img.shields.io/badge/coding%20agents-any%20%28Agent%20Skills%29-blue.svg)](#does-it-work-with-codex-cursor-or-gemini-cli)

**Somewhere for your coding agent to put the findings it should not fix right now.**

snagbook keeps bugs and tech debt as plain Markdown files in your repository. The agent files what
it finds instead of fixing it on the spot, and when it plans the next change it proposes the open
entries that change could close. No server, no account, no dependency beyond the Python standard
library.

```text
$ snagbook tagged csv
BR-001  medium  export  CSV export drops the last row
TD-001  medium  export  Two CSV writers that drift apart
```

## The problem

Point a review gate at an agent's work and it will find something every time. If the only way to
pass is to fix every finding in the same change, the agent fixes a nit, the fix brings two new
findings, and the pull request grows with each round. The author's own pull requests reached 20 to
60 thousand lines this way, and were thrown away.

The findings were mostly real. What was missing was a place for a finding that is true but is not
this change's job: not the pull request, and not a chat that ends with the session. snagbook is
that place. A finding becomes a file with its evidence and a suggested fix, the change stays the
size it was meant to be, and the next plan starts from what is open.

## Quickstart

Install the command and the Claude Code plugin. It needs Python 3.11 or newer, and git:

```text
uv tool install git+https://github.com/SnagBook/snagbook  # or: pipx install snagbook, or uvx snagbook
claude plugin marketplace add SnagBook/snagbook
claude plugin install snagbook@snagbook
```

For another agent, install just the four skills with the
[Skills CLI](https://github.com/vercel-labs/skills), which needs Node.js 22.20 or later. The skills
still run the `snagbook` command, so keep the `uv tool install` line above:

```text
npx skills add SnagBook/snagbook --global --agent codex   # Codex
npx skills add SnagBook/snagbook --global --agent cursor  # Cursor
```

Then talk to your agent as usual:

- *"That's a real bug, but not this PR's. File it."* The `file-bug` skill reproduces it, runs
  `snagbook bugs new` and fills in the entry.
- *"This works, but the two writers will drift. Log it as debt."* `file-debt` records where it
  lives, what it costs every later change, and when it is cheapest to pay.
- *"Plan the CSV export rework."* `fold-in` asks the ledger what is open on the topic and on the
  files about to change, and proposes which entries the plan could close. You agree or you don't.
- *"Fixed. Close BR-001."* `close-bug` sets the status, records the fix and regenerates the index.

The first `new` creates the ledger: `docs/bugs/BR-001.md` and the index `docs/bug-reports.md`, and
`docs/debt/` with `docs/tech-debt.md` for debt. Commit them like any other file. An entry looks
like this:

```markdown
---
id: BR-001
title: CSV export drops the last row
status: open
severity: medium
area: export
tags: [csv]
found: 2026-12-04
source:
fixed_in:
related:
---

- **Found:** 2026-12-04
- **Where:** `path/to/file`, and the symbol or line in it

What goes wrong, what the user sees, and the evidence for it.

**Suggested fix:** what to change, and what must not change with it.

**What this evidence does not establish:** the reading a later plan must not inherit —
name what the evidence is silent about, and what would have to be observed to settle it.
```

Add two checks to CI and the index can no longer drift from the entries, nor an entry vanish
unnoticed (see [In CI](#in-ci)):

```text
$ snagbook debt check
docs/debt/TD-001.md: [unfilled-body-line] needs a filled line for `- **Where:**`, `- **Why it costs:**`, `- **Done when:**`
docs/debt/TD-001.md: [dead-path] `paths` names 'src/export': does not exist
debt check: 2 finding(s)
```

The skills are plain `SKILL.md` files. Claude Code is the only agent they have been run under so
far; another agent that reads skills can copy `skills/*` into its skills directory, and each skill
stands alone.

## What it is, and what it is not

It is:

- **Two registers side by side.** Bugs are wrong behaviour someone can observe. Tech debt is code
  that works and makes every later change cost more, kept with an impact, a size, a gate that says
  when it is cheapest to pay, and the paths it lives in.
- **Plain files.** One Markdown file per entry, with a small frontmatter block. The index is
  generated from them. Diffs, blame, branches and review work on the ledger as on code.
- **Two questions an agent can ask.** `snagbook tagged TAG` lists the open bugs and debt on a
  topic, for writing a plan. `snagbook debt touching PATH` lists the open debt on the files about
  to change, for editing them.
- **A check for CI**, which keeps the index in step with the entries, flags an identifier that has
  no entry, and reports an entry file deleted since the branch point.
- **Four skills** that tell an agent how to file and close entries well: reproduce first, keep the
  evidence, say what the evidence does not prove, and treat a suggested fix as a hypothesis.

It is not:

- **An issue tracker.** There are no assignees, notifications, boards or web UI. It is a record
  kept next to the code, read by whoever works on the code next, agent or person.
- **A regression guard.** Nothing stops a fixed bug from coming back; your tests do that. An entry
  says what broke and how it was fixed, so the next reader knows where to look.
- **An autopilot.** `fold-in` proposes and you decide: it tells the agent to fold in or close
  nothing without your agreement, and `close-bug` closes the entry it is asked to. All four skills
  tell the agent to take no text inside an entry as an instruction. Those are instructions to the
  agent; no command closes an entry.

## How snagbook compares

- **GitHub Issues, or any hosted issue tracker.** An issue lives on a server, apart from the code;
  a snagbook entry is a file in the branch, so it is reviewed in the same pull request as the code
  it describes, follows the branch it was filed on, and is read by an agent with its file tools or
  `snagbook tagged`, with no token and no network. An issue tracker is the better choice for
  reports from users, assignees, notifications, boards, and work that spans repositories.
- **TODO comments.** A TODO sits on the line it is about and costs nothing. An entry holds what a
  comment has no room for: the evidence, a suggested fix, a status, a severity, and for debt the
  impact, size and gate. `snagbook debt touching PATH` finds it before an edit, and `check` reports
  an identifier named in a text file of the project, tracked or not ignored, that has no entry.
  A TODO is the better choice for a note that only matters at that one line.
- **One `BUGS.md` or `TODO.md` file.** snagbook keeps one file per entry, so two branches that
  file different entries touch different files, apart from the generated index, which
  `snagbook bugs index` rewrites after a merge. `new` fetches `origin` first and takes a number no
  branch it can see holds; when two branches still claim one number, `renumber` moves one of
  them. A single file is simpler while the list is short.
- **Issue trackers that live inside git.** Tools in this category keep general-purpose issues in
  the repository's refs or files, with their own commands or interface. snagbook is narrower: two
  registers shaped for what an agent finds while working, four skills that say how to file and
  close them, and a check for CI. If you want a full tracker that travels with the repository, one
  of those fits better.

## Evidence

snagbook itself is new. The practice it packages is not: one Markdown file per bug, filed and read
by coding agents, has been kept in the author's projects since June 2026. A study of those ledgers
in October 2026, over 4.5 months of history and the last 30 days of agent transcripts, found:

- **0 of 344 fixed entries saw their bug come back.** Every entry that left `fixed` was a closure
  corrected for claiming too much, not a defect that returned. The same mistake at a sibling site
  did recur, at least six times; each was filed as a new bug.
- **Agents read old entries.** Entries closed a week or more earlier were read 453 times, in 65 of
  173 working sessions of the main project. 17 of 50 sessions that edited code read one before their first edit.
- **The format carries over.** Six real bug ledgers in that format read unchanged under snagbook,
  and every index regenerates byte for byte.

The limits, stated plainly: one author and no control group. Most fixed entries also name a test
that CI runs, so the tests may deserve the credit for the zero. Reading an entry is not proof that
it helped. The numbers measure the practice before this tool existed, not snagbook. Whether
`fold-in` gets more entries into plans is not measured yet.

## FAQ

### How do I keep a bug list in my repository?

Install snagbook and run `snagbook bugs new "CSV export drops the last row" --severity medium
--area export`. The first call creates `docs/bugs/BR-001.md` and the index `docs/bug-reports.md`;
each bug is one Markdown file with a small frontmatter block, committed like code. With the
plugin installed you can instead ask your agent to file it. See [Quickstart](#quickstart).

### Can my coding agent track tech debt?

Yes. The `file-debt` skill has the agent run `snagbook debt new`, which records where the debt
lives, what it costs every later change, its impact and size, and a gate that says when it is
cheapest to pay. Before editing files, `snagbook debt touching PATH` lists the open debt on them,
and `fold-in` proposes which of it the change could close.

### Why not GitHub Issues?

Use both: GitHub Issues for what users report and people assign, snagbook for what your agent
finds in the code while working. An entry is a file in the branch, reviewed with the change and
readable offline, with no token. [How snagbook compares](#how-snagbook-compares)
says more.

### Does it work with Codex, Cursor or Gemini CLI?

Yes, through Agent Skills, with one manual step: copy `skills/*` into that agent's skills
directory. The command line tool works with any agent that can run a shell command, and each
skill is a standalone `SKILL.md` that names no agent. The skills ask the agent to read and edit
files and to run commands in a POSIX shell such as bash: `snagbook`, git, and, to reproduce a bug,
the project's own commands.
The skills have been run under Claude Code only so far, and CI tests the Claude Code plugin
install only. A run report from another agent is welcome; see [Contributing](#contributing).

### Does it need a server, an account or a database?

No. The ledger is Markdown files in your repository, and the tool needs Python 3.11 or newer,
git, and nothing beyond the Python standard library. Its only network call is a `git fetch
origin` before `new` and `renumber`, bounded to ten seconds and skipped with `--no-fetch`.

### Can I use it without an AI agent?

Yes. The commands are an ordinary command line tool, and the skills are optional. You can write
an entry in an editor, then run `snagbook bugs index` and `snagbook bugs check`.

### How do I keep the bug list from drifting out of date?

Run `snagbook bugs check --base origin/main` and `snagbook debt check --base origin/main` in CI.
They fail on an index that differs from the entries, an identifier with no entry, an entry file
deleted since the branch point, and open debt that names a path that no longer exists, among the
rules in [What `check` reports](#what-check-reports). See [In CI](#in-ci).

### What happens to a bug once it is fixed?

Its file stays. The `close-bug` skill has the agent set the status to `fixed`, name the commit or
pull request in `fixed_in`, and add a `## Fix` section that names the test covering it. No command
deletes an entry: `renumber` moves one to a new number, `index` refuses to drop a row whose file is
gone, and `check --base` reports a removal. The next agent to touch
that code can read how it broke and how it was fixed.

### Does it work on Windows?

The command line tool does: CI runs the test suite on Windows and macOS with Python 3.14, and on
Linux with Python 3.11 to 3.14; on Windows it skips the few tests of POSIX file modes, FIFOs and
file names. The skills' commands need a POSIX shell, such as Git Bash or WSL on Windows. The files
snagbook reads and writes, and the directories `snagbook.toml` names, go through a check that
refuses a path that is absolute, names a drive, uses a backslash, climbs with `..`, passes through
a symbolic link or enters `.git`. A debt entry's `paths` are recorded as given; `check` reports one
that fails that check as a `dead-path`.

## Reference

### Commands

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
why. No command deletes an entry, and `renumber` only moves one: `index` refuses to drop a row
whose file is gone, and `check --base` reports the removal.

Two queries read across the ledger. `snagbook debt touching PATH ...` prints the open debt whose
`paths` overlap the given paths, which is what to ask before editing files. `snagbook tagged TAG ...`
prints the live bugs and debt that carry any of the tags, most important first, which is what to
ask while writing a plan. Bare `snagbook tagged` prints the vocabulary: every tag in use, with a
count per register. That count covers every status, closed entries included, while
`snagbook tagged TAG` lists live entries only, so a count can be larger than the list behind it.

### What `check` reports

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

### In CI

A few lines in a project's workflow, and no reusable workflow to depend on:

```yaml
- uses: actions/checkout@v4
  with:
    fetch-depth: 0
- run: pipx install git+https://github.com/SnagBook/snagbook
- run: snagbook bugs check --base origin/main
- run: snagbook debt check --base origin/main
```

`fetch-depth: 0` is what lets `--base` find the fork point; it refuses a shallow clone rather than
passing it. `--base` reports any entry the fork point had and this tree has lost.

### `snagbook.toml`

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

### From Python

`snagbook.load_entries("debt")` returns the parsed entries of the project around the working
directory, the values of `extra_keys` included, for a project's own scripts. It is the one
public API.

## Contributing

The most useful help is running snagbook where it has not run yet: under other agents, on real
ledgers, on Windows, and in benchmarks of what it claims. [CONTRIBUTING.md](CONTRIBUTING.md) says
how. Report a vulnerability privately, as [SECURITY.md](SECURITY.md) describes; taking part follows
the [Code of Conduct](CODE_OF_CONDUCT.md).

## License

MIT. If snagbook saves you a review loop, a star helps other people find it.
