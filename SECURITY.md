# Security policy

snagbook is a command line tool that reads and writes Markdown files inside a git repository, and
four skills that tell a coding agent how to use it. The skills are text an agent follows, so their
wording is as security-relevant as the code.

## Reporting a vulnerability

**Use GitHub's private vulnerability reporting:**
<https://github.com/SnagBook/snagbook/security/advisories/new>

That opens a private advisory only the maintainer can see. Please do **not** open a public issue
for anything listed under "What counts" below. If private reporting is unavailable to you, open a
public issue that says only "I have a security report and cannot use private reporting", without
details, and a private channel will be arranged.

Include `snagbook --version`, your operating system and Python version, and the smallest ledger
and command that show the problem. This is a single-maintainer project: expect a first reply
within a week. Reporters are credited in the advisory and the changelog unless they ask otherwise.

## What counts

In scope:

- **Paths.** Any way a value from the command line, an entry or `snagbook.toml` makes snagbook read
  or write outside the project root, follow a symbolic link, or write inside `.git`.
- **Shell injection through the skills.** A title, area, tag or path that reaches the shell as
  code when an agent follows a skill. The skills pass every value through a quoted heredoc, and
  `tests/test_skills.py` checks each command in them.
- **Instructions hidden in entries.** Wording in a skill that leads an agent to act on text found
  inside an entry, or to fold in or close an entry without the user's agreement.
- **Lost records.** Any way `index` or `renumber` destroys an entry, or a line of an index that
  snagbook did not write, without refusing.
- **The release channels.** Any way to publish to PyPI other than from a final version tag on
  `main` through the release workflow, or to change what the plugin installs without a commit on
  `main`. The Claude Code plugin installs from `main`; Anthropic's plugin directory reads the
  `directory` branch.

Out of scope:

- Prompt injection that reaches the agent through other content in the user's session. The skills
  tell the agent to treat entry text as data; they do not change how the agent treats anything
  else it reads.
- Anything that needs write access to the repository the ledger lives in: whoever can commit there
  can already change its code.

## Supported versions

Only the latest release is supported, and a security fix ships as a new patch release, which
reaches PyPI and the plugin's next update.
