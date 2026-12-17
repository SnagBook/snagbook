# Changelog

Newest first.

## 0.2.3

- GitHub Copilot can install snagbook as a plugin: a `plugin.json` at the repository root describes
  it in the Agent Plugins 1.0.0 format that Copilot and the awesome-copilot marketplace read. The
  tests fail when its fields differ from the Claude Code plugin's.

## 0.2.2

- The repository moved to the SnagBook organization: it is now github.com/SnagBook/snagbook, and
  the plugin installs from the `SnagBook/snagbook` marketplace.
- The package is on PyPI: `pipx install snagbook`, or `uvx snagbook <command>` to run it without
  installing. Each release is published from its version tag through trusted publishing, with no
  stored token.

## 0.2.1

The first public release: what a review of the whole repository found before publication.

- A path whose component carries a drive letter is refused, so a path can no longer leave the root
  on Windows.
- A directory below the root that holds its own `snagbook.toml` is a project of its own: the outer
  project neither searches nor rewrites its files, nor reports its identifiers as dangling.
- `new` refuses a list item that would not read back as itself, such as a path holding a comma, and
  the reader refuses an item a YAML reader would not take for one plain string.
- The skills pass every value as `--option="$value"` and the title after `--`, so a value starting
  with `-` is not taken for an option; list options extend, so `--paths=a --paths=b` works.
- The reader refuses `key:value` with no blank after the colon, and a quote its quotes do not escape.
- `debt touching .` at the root lists every open entry with paths; an empty path is refused.
- An `OSError` is reported as the machine's, not as an internal error, and `renumber` searches before
  its first write.
- The README opens with the problem, a quickstart through the agent, and the evidence with its limits.
- The repository moves to `github.com/SnagBook/snagbook`; the skills and the install lines say so.
- CONTRIBUTING and issue templates for bug reports and run reports.

## 0.2.0

- `snagbook debt new`, `check`, `check --base`, `index` and `renumber`: a tech-debt register beside
  the bug one, with an impact, a size, a gate, the paths an entry lives in, and three body lines
  that `check` reports until they are filled.
- `snagbook debt touching PATH ...` lists the open debt on the paths about to change.
- Tags on entries in both registers, and `snagbook tagged [TAG ...]`: the tags in use with a count
  per register, or the live bugs and debt that carry any of the given tags.
- The `file-debt` and `fold-in` skills; `file-bug` now picks tags from `snagbook tagged` and gives
  its area through a quoted heredoc as it does the title.

## 0.1.0

- `snagbook bugs new`, `check`, `check --base`, `index` and `renumber`: a bug ledger of plain
  Markdown files, created on first use, with no setup and no dependency beyond the Python standard
  library.
- The `file-bug` and `close-bug` skills, and a Claude Code plugin that installs them.
