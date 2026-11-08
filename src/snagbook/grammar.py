"""The frontmatter: a deliberately flat subset of YAML, read and written with the standard library.

`key: value` lines between `---` fences, no nesting. A scalar is plain or double-quoted with `\\"`
and `\\\\` as its only escapes; a list is a bare inline `[a, b]`. The subset stays valid YAML, so
anything a YAML reader would take for something other than a plain string is refused rather than
guessed at: a bug report that silently loses its status is worse than one that fails the guard.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date

_FRONTMATTER = re.compile(r"\A---\n(.*?)\n---\n\n?(.*)\Z", re.DOTALL)
_KEY_VALUE = re.compile(r"\A([a-z_]+):[ \t]*(.*)\Z")
_ISO_DATE = re.compile(r"\A[0-9]{4}-[0-9]{2}-[0-9]{2}\Z")
# YAML's whole indicator set as a leading character, `: ` or ` #` inside, or a trailing `:`: a bare
# `#412 in the tracker` reads as a comment to a YAML reader, and `a:` as a nested mapping.
_NEEDS_QUOTING = re.compile(r"\A[-?:,\[\]{}#&*!|>'\"%@`]|: | #|:\Z")


class EntryError(Exception):
    """A file the grammar cannot read; the message names the file, and the line when it can."""


def split(text: str, where: str) -> tuple[list[tuple[int, str, str]], str]:
    """Each frontmatter line as (line number, key, raw value), and the body after the block. Only
    LF ends a line, once CRLF and CR are translated: any other separator stays in its value, where
    the refusal of control characters sees it."""
    match = _FRONTMATTER.match(text.replace("\r\n", "\n").replace("\r", "\n"))
    if match is None:
        raise EntryError(f"{where}: no `---` frontmatter block at the top of the file")
    lines: list[tuple[int, str, str]] = []
    for number, line in enumerate(match.group(1).split("\n"), start=2):
        if not line.strip():
            continue
        if line[:1] in (" ", "\t"):
            raise EntryError(f"{where}:{number}: nested frontmatter is not supported")
        key_value = _KEY_VALUE.match(line)
        if key_value is None:
            raise EntryError(f"{where}:{number}: expected `key: value`, got {line!r}")
        key = key_value.group(1)
        if any(key == seen for _, seen, _ in lines):
            raise EntryError(f"{where}:{number}: duplicate key `{key}`")
        lines.append((number, key, key_value.group(2)))
    return lines, match.group(2)


def holds_control(value: str) -> bool:
    """Whether `value` holds a control or format character, or a Unicode line separator."""
    return any(unicodedata.category(character) in ("Cc", "Cf", "Zl", "Zp") for character in value)


def _refuse_controls(value: str, key: str, where: str) -> str:
    if holds_control(value):
        raise EntryError(f"{where}: `{key}` holds a control or format character")
    return value


def unquote(raw: str, key: str, where: str) -> str:
    """The string a scalar denotes."""
    raw = _refuse_controls(raw.strip(" \t"), key, where).strip()
    if not raw.startswith('"'):
        if _NEEDS_QUOTING.search(raw):
            raise EntryError(f"{where}: `{key}` needs double quotes around {raw!r}")
        return raw
    body = raw[1:-1]
    # The closing quote closes only after an even run of backslashes, since `\\` is an escape:
    # the writer writes a value ending in `\` as `"…\\"`.
    if len(raw) < 2 or not raw.endswith('"') or (len(body) - len(body.rstrip("\\"))) % 2:
        raise EntryError(f"{where}: `{key}` has an unterminated quoted value")
    out: list[str] = []
    index = 0
    while index < len(body):
        if body[index] == "\\":
            following = body[index + 1]
            if following not in ('"', "\\"):
                raise EntryError(f"{where}: `{key}` uses an unsupported escape {following!r}")
            out.append(following)
            index += 2
        else:
            out.append(body[index])
            index += 1
    return "".join(out)


def bare_list(raw: str, key: str, where: str) -> tuple[str, ...]:
    """The items of `[a, b]`; an empty value is the empty list."""
    raw = raw.strip(" \t")
    if not raw:
        return ()
    if not (raw.startswith("[") and raw.endswith("]")):
        raise EntryError(f"{where}: `{key}` must be an inline list like `[a, b]`")
    items = tuple(item.strip(" \t") for item in raw[1:-1].split(","))
    return tuple(_refuse_controls(item, key, where) for item in items if item)


def iso_date(value: str, key: str, where: str) -> str:
    """`value` back, once it is `YYYY-MM-DD` and a day that exists. `date.fromisoformat` alone
    takes `20260230`'s compact form and `2026-W33-1`; the shape alone takes `2026-02-30`."""
    if not _ISO_DATE.match(value):
        raise EntryError(f"{where}: `{key}` must be an ISO date (YYYY-MM-DD), got {value!r}")
    try:
        date.fromisoformat(value)
    except ValueError as error:
        raise EntryError(f"{where}: `{key}` names a date that does not exist: {value!r}") from error
    return value


def field_line(key: str, value: str) -> str:
    """`key: value`, quoted exactly when the reader would refuse it bare; `key:` when empty, since
    an editor strips a trailing space on save."""
    if _NEEDS_QUOTING.search(value):
        value = '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'
    return f"{key}: {value}" if value else f"{key}:"


def list_line(key: str, items: tuple[str, ...]) -> str:
    return f"{key}: [{', '.join(items)}]" if items else f"{key}:"
