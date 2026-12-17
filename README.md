# snagbook skills

snagbook keeps bugs and tech debt as plain Markdown files in your repository. Your coding agent
files what it finds instead of fixing it on the spot, and when it plans the next change it proposes
the open entries that change could close. No server, no account. The project lives at
[SnagBook/snagbook](https://github.com/SnagBook/snagbook).

This plugin holds four Agent Skills:

- [`file-bug`](skills/file-bug/SKILL.md): file a bug entry a later reader can act on, with the
  reproduction, the evidence and its boundary, and a suggested fix marked as a hypothesis.
- [`file-debt`](skills/file-debt/SKILL.md): file a tech-debt entry with where it lives, what it
  costs every later change, when to pay for it, and the end state that closes it.
- [`fold-in`](skills/fold-in/SKILL.md): propose which open bugs and debt a plan or an edit could
  absorb, and close what was folded in, with your agreement.
- [`close-bug`](skills/close-bug/SKILL.md): close an entry correctly, and repair a merge that
  conflicts on the ledger.

## It needs the snagbook CLI

The skills run the `snagbook` command. It needs Python 3.11 or newer and git. Install it with any
one of:

```sh
pipx install snagbook
uv tool install snagbook
```

or run it without installing as `uvx snagbook <command>`.

## The full plugin

This skill-only plugin is what the Anthropic plugin directory lists. The same four skills also
install from the project's own marketplace:

```text
claude plugin marketplace add SnagBook/snagbook
claude plugin install snagbook@snagbook
```

## Privacy

The skills are a set of instructions and hold no code, hooks or MCP servers. The `snagbook` CLI
reads and writes Markdown files in your repository and runs `git` there; it opens no network
connection, needs no account and sends nothing anywhere.

## License

[MIT](LICENSE)
