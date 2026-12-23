# Contributing to snagbook

Thank you for looking. The most useful help right now is not new features. It is evidence: running
snagbook where its author has not, and measuring what it claims.

## Where help counts most

- **Other agents.** The skills have only been run under Claude Code. Install snagbook, copy
  `skills/*` into the skills directory of Codex, Cursor, Gemini CLI or another agent, ask it to file
  and close a bug, and open a *Run report* issue with what it did and what it got wrong.
- **Benchmarks.** Two claims are still unmeasured: that filing a finding instead of fixing it keeps
  a change small through review rounds, and that `fold-in` gets open entries into the next plan. A
  repeatable setup for either, with the numbers and the script, is welcome as an issue first, then
  a pull request under `bench/`.
- **Real ledgers.** If you keep bugs or debt as Markdown files already, run `snagbook bugs check`
  and `snagbook debt check` on a copy and report what it refuses that it should read.
- **Platforms.** Windows paths, case folding and console encodings get the least use. A failing
  case on any platform is a good bug report.

## Reporting a bug

Open a *Bug report* issue with `snagbook --version`, your OS and Python version, the exact command
and its full output, and what you expected. A ledger that reproduces it, cut down to a few files,
helps most.

## Working on the code

```text
git clone https://github.com/SnagBook/snagbook
cd snagbook
uv sync --locked
uv run pytest -q --cov
uv run ruff check . && uv run ruff format --check .
uv run mypy
```

Before you open a pull request, all four must pass. What CI expects beyond that:

- **No runtime dependencies.** The package uses the Python standard library only, on Python 3.11
  and newer.
- **Full coverage.** Line and branch coverage stays at 100%. A new rule or refusal comes with a
  test that fails without it.
- **A reproduced case behind every check.** A new `check` rule names the real case it catches.
- **Skills pass values through quoted heredocs.** `tests/test_skills.py` enforces this for every
  command in a skill: a title, an area or a path is data and must never reach the shell unquoted.
- **The repository gate.** CI refuses some words and home-directory paths in any file, commit
  message or branch name. If it fails, the log names the file and the list line; ask in the pull
  request if the reason is unclear.

Keep a pull request to one change and say how you checked it. Pull requests land by fast-forward,
so rebase on `main` rather than merging it in.

Using a coding agent to write your change is fine. You are still the author: read the diff, and run
the checks yourself.

## Releasing

A release bumps the version in `src/snagbook/__init__.py`, `.claude-plugin/plugin.json` and the
root `plugin.json` (the manifest GitHub Copilot reads), where the tests fail if any of the three
disagree. It also bumps the example in `.github/ISSUE_TEMPLATE/run-report.yml` and adds a
`CHANGELOG.md` section. Once that pull request is merged, push a `vX.Y.Z` tag on `main`:
`release.yml` checks the tag against the built files and publishes to PyPI.

## The plugin directory's branch

Anthropic's plugin directory reads neither the tag nor `main`: it follows the `directory` branch,
which holds a skill-only plugin (`.claude-plugin/plugin.json`, the four skills under `skills/`,
`README.md`, `LICENSE`), because the directory takes only Markdown, text, JSON, YAML and images
from an organization that is not Verified, and the plugin at the root also ships the Python
package. The branch keeps its own wording, because the directory refuses text that `main` needs:
no install commands, no shell blocks and no shell variables, in the skills or the README. So once
a release is published, do not copy the skills from its tag. Carry over by hand what changed in
them, in the branch's wording, and set the branch's `version` to the new one, since a directory
install is offered an update only when it changes:

```sh
git switch directory
git diff vA.B.C vX.Y.Z -- skills LICENSE  # A.B.C: the version the branch holds
# set "version": "X.Y.Z" in .claude-plugin/plugin.json
claude plugin validate --profile directory --strict .
git commit -am "chore: skill-only plugin for the Anthropic directory, from vX.Y.Z"
git push origin directory
git switch main
```

The directory scans the new commit within about 6 hours, or at once with **Check for new
commits** on the plugin's page; if a passing version does not go live by itself, select
**Publish** there.

## License

By contributing you agree that your work is released under the [MIT License](LICENSE).
