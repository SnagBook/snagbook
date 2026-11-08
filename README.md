# snagbook

Bugs and tech debt as plain files in your repo, kept by your coding agent and folded into its next
plan. Each entry is one Markdown file with a small frontmatter block, the index is generated from
the entry files, and a check in CI keeps the two honest; there is no server, no setup and no
dependency beyond the Python standard library. While the repository is private, install the
command with `uv tool install git+ssh://git@github.com/Nezhinskiy/snagbook`.
