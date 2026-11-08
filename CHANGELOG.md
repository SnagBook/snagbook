# Changelog

Newest first. Every entry is written for users.

## 0.2.0

- `snagbook debt new`, `check`, `check --base`, `index` and `renumber`: a tech-debt register beside
  the bug one, with an impact, a size, a gate, the paths an entry lives in, and three body lines
  that `check` reports until they are filled.
- `snagbook debt touching PATH ...` lists the open debt on the paths about to change.
- Tags on entries in both registers, and `snagbook tagged [TAG ...]`: the tags in use with a count
  per register, or the live bugs and debt that carry any of the given tags.
- The `file-debt` and `fold-in` skills; `file-bug` now picks tags from `snagbook tagged` and gives
  its area through a quoted heredoc as it does the title.
- `snagbook debt check --base origin/main` for a project's CI beside the bug one.

## 0.1.0

- `snagbook bugs new`, `check`, `check --base`, `index` and `renumber`: a bug ledger of plain
  Markdown files, created on first use, with no setup and no dependency beyond the Python standard
  library.
- The `file-bug` and `close-bug` skills, and a Claude Code plugin that installs them.
