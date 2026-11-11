"""The project: its root and config, the one path walk, the one write path, and the git helper."""

from __future__ import annotations

import contextlib
import fnmatch
import os
import re
import secrets
import shutil
import stat
import subprocess
import time
import tomllib
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath
from typing import Any

from snagbook.grammar import EntryError, lf
from snagbook.registers import REGISTERS, TAG, Entry, Register, id_pattern, parse_entry

CONFIG = "snagbook.toml"
_REPLACE_ATTEMPTS = 5
_REPLACE_PAUSE = 0.05


class Refusal(Exception):
    """Nothing was proved or written; exit 2."""


class Unfinished(Exception):
    """Work started and did not finish; the message says what to run next. Exit 1."""


class GitTimeout(Refusal):
    """A git call ran past its bound."""


@dataclass(frozen=True)
class Ledger:
    """One register as this project keeps it; both paths are root-relative and normalised."""

    register: Register
    directory: str
    index: str
    extra_keys: tuple[str, ...]
    check_paths: bool


@dataclass(frozen=True)
class Project:
    root: Path
    ledgers: Mapping[str, Ledger]
    allowed_tags: frozenset[str] | None


def git(root: Path, *args: str, timeout: float = 30) -> subprocess.CompletedProcess[str]:
    """Run git in `root` with an empty stdin, no prompt and a bound; the caller judges the exit.
    Output is decoded once, after the run: text mode would turn a CR inside a name into LF. The C
    locale, because under a UTF-8 one `git grep -E` skips a line that is not valid UTF-8."""
    try:
        done = subprocess.run(
            ["git", *args],
            cwd=root,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C"},
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError as error:
        raise Refusal("git is not installed, or not on PATH") from error
    except subprocess.TimeoutExpired as error:
        raise GitTimeout(f"`git {' '.join(args)}` did not finish within {timeout:g} s") from error
    out, err = (stream.decode("utf-8", "surrogateescape") for stream in (done.stdout, done.stderr))
    return subprocess.CompletedProcess(done.args, done.returncode, out, err)


def normalise(value: str) -> str:
    """`value` spelled as the tree spells it: `./bugs`, `bugs/` and `bugs/.` are `bugs`."""
    if "\\" in value:
        raise Refusal(f"{value!r}: a backslash is not a path separator here")
    if value.startswith("/"):
        raise Refusal(f"{value!r}: an absolute path is not allowed")
    parts = [part for part in value.split("/") if part not in ("", ".")]
    # On any component: Windows joins `C:..` to a path as `..`, and `D:x` as another drive.
    if any(PureWindowsPath(part).drive for part in parts):
        raise Refusal(f"{value!r} names a drive")
    if ".." in parts:
        raise Refusal(f"{value!r} leaves the root")
    if not parts:
        raise Refusal(f"{value!r} names no path")
    return "/".join(parts)


def contained(root: Path, relative: str) -> Path:
    """`root / relative`, once no component is `.git`, a symlink, or spelled otherwise than its
    directory lists it (`docs/Bugs` for `docs/bugs` where the filesystem folds case). The walk
    stops at the first component that does not exist yet: nothing below it can be a link."""
    parts = normalise(relative).split("/")
    if any(part.casefold() == ".git" for part in parts):
        raise Refusal(f"{relative!r} enters a `.git` directory")
    here = root
    for depth, part in enumerate(parts, start=1):
        try:
            mode = os.lstat(here / part).st_mode
        except (FileNotFoundError, NotADirectoryError):
            break
        if part not in os.listdir(here):
            raise Refusal(f"{relative!r}: {part!r} is not spelled as its directory lists it")
        if stat.S_ISLNK(mode):
            raise Refusal(f"{relative!r} passes through a symlink at {'/'.join(parts[:depth])!r}")
        here = here / part
    return root.joinpath(*parts)


def read_text(root: Path, relative: str, *, raw: bool = False) -> str:
    """A regular file's UTF-8 text, line ends translated to LF unless `raw`; `EntryError` naming
    `relative` for anything that is not one. A FIFO is never opened."""
    try:
        path = contained(root, relative)
        if not stat.S_ISREG(os.lstat(path).st_mode):
            raise EntryError(f"{relative}: is not a regular file")
        text = path.read_bytes().decode("utf-8")
    except Refusal as error:
        raise EntryError(str(error)) from error
    except UnicodeDecodeError as error:
        raise EntryError(f"{relative}: is not valid UTF-8 ({error.reason})") from error
    except OSError as error:
        raise EntryError(f"{relative}: could not be read ({error.strerror})") from error
    return text if raw else lf(text)


def _replace(temp: Path, target: Path) -> None:
    """`os.replace`, again after a pause on `PermissionError`: Windows refuses it for a moment
    while another process holds the target, as two `new` runs regenerating the index do."""
    for _ in range(_REPLACE_ATTEMPTS - 1):
        try:
            os.replace(temp, target)
        except PermissionError:
            time.sleep(_REPLACE_PAUSE)
        else:
            return
    os.replace(temp, target)


def write_within(root: Path, relative: str, data: bytes, *, exclusive: bool = False) -> None:
    """The only writer of files. A temp file beside the target, created `0o666` so the umask
    applies, then renamed over it keeping an existing target's mode, or, when `exclusive`, linked
    to a name that must not exist yet: a reader never sees a partial file."""
    target = contained(root, relative)
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(f".{target.name}.{secrets.token_hex(8)}.tmp")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    with os.fdopen(os.open(temp, flags, 0o666), "wb") as handle:
        handle.write(data)
    try:
        if exclusive:
            os.link(temp, target)
        else:
            if target.exists():
                shutil.copymode(target, temp)
            _replace(temp, target)
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(temp)


def remove_within(root: Path, relative: str) -> None:
    os.unlink(contained(root, relative))


def _strings(value: object) -> bool:
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


_Kinds = Mapping[str, tuple[Callable[[object], bool], str]]
_LEDGER_KEYS: _Kinds = {
    "directory": (lambda value: isinstance(value, str), "a string"),
    "index": (lambda value: isinstance(value, str), "a string"),
    "extra_keys": (_strings, "a list of strings"),
}
# `check_paths` turns off a rule over a `paths` list, so a register with none has no such key.
_PATHS_KEYS: _Kinds = {
    **_LEDGER_KEYS,
    "check_paths": (lambda value: isinstance(value, bool), "true or false"),
}
_TAGS_KEYS: _Kinds = {"allowed": (_strings, "a list of strings")}


def _table(config: dict[str, Any], name: str, kinds: _Kinds) -> dict[str, Any]:
    table = config.get(name, {})
    if not isinstance(table, dict):
        raise Refusal(f"{CONFIG}: `{name}` must be a table")
    for key, value in table.items():
        if key not in kinds:
            raise Refusal(f"{CONFIG}: unknown key `{name}.{key}`")
        check, shown = kinds[key]
        if not check(value):
            raise Refusal(f"{CONFIG}: `{name}.{key}` must be {shown}")
    return table


def _config(root: Path) -> dict[str, Any]:
    try:
        config = tomllib.loads(read_text(root, CONFIG))
    except EntryError as error:
        raise Refusal(str(error)) from error
    except tomllib.TOMLDecodeError as error:
        raise Refusal(f"{CONFIG}: {error}") from error
    unknown = sorted(set(config) - {*REGISTERS, "tags"})
    if unknown:
        raise Refusal(f"{CONFIG}: unknown table `{unknown[0]}`")
    return config


def load_project(start: Path | None = None) -> Project:
    """The project around `start`, the working directory by default: the nearest directory up
    holding `snagbook.toml`, never above the git toplevel, else the toplevel."""
    here = (start or Path.cwd()).resolve()
    top = git(here, "rev-parse", "--show-toplevel")
    if top.returncode != 0:
        raise Refusal("not inside a git work tree")
    toplevel = Path(top.stdout.rstrip("\n")).resolve()
    candidates = [here, *here.parents]
    root, config = toplevel, dict[str, Any]()
    for candidate in candidates[: candidates.index(toplevel) + 1]:
        if os.path.lexists(candidate / CONFIG):
            root, config = candidate, _config(candidate)
            break
    ledgers: dict[str, Ledger] = {}
    for name, register in REGISTERS.items():
        table = _table(config, name, _PATHS_KEYS if "paths" in register.lists else _LEDGER_KEYS)
        extra = tuple(table.get("extra_keys", ()))
        clash = [key for key in extra if key in register.keys]
        if clash:
            raise Refusal(f"{CONFIG}: `{name}.extra_keys` names the core key `{clash[0]}`")
        directory = normalise(table.get("directory", register.directory))
        index = normalise(table.get("index", register.index))
        for path in (directory, index):
            contained(root, path)
        ledgers[name] = Ledger(register, directory, index, extra, table.get("check_paths", True))
    allowed = _table(config, "tags", _TAGS_KEYS).get("allowed")
    for tag in allowed or ():
        if not TAG.fullmatch(tag):
            raise Refusal(
                f"{CONFIG}: `tags.allowed` holds {tag!r}, which is not a lower-case hyphenated tag"
            )
    return Project(root, ledgers, None if allowed is None else frozenset(allowed))


def entry_paths(project: Project, ledger: Ledger) -> list[str]:
    """Root-relative paths of every `<PREFIX>-*.md` directly in the ledger's directory, sorted."""
    try:
        names = os.listdir(contained(project.root, ledger.directory))
    except FileNotFoundError:
        return []
    pattern = f"{ledger.register.prefix}-*.md"
    return sorted(
        f"{ledger.directory}/{name}" for name in names if fnmatch.fnmatchcase(name, pattern)
    )


def entry_shape(ledger: Ledger) -> re.Pattern[str]:
    """An entry file's root-relative path, its digits as group 1; use with `fullmatch`."""
    identifier = id_pattern(ledger.register.prefix).pattern
    return re.compile(rf"{re.escape(ledger.directory)}/{identifier}\.md")


def read_entries(
    project: Project, ledger: Ledger
) -> tuple[list[Entry], list[tuple[str, EntryError]]]:
    """Every entry that parses, by number, and (path, error) for every one that does not, by
    path."""
    entries: list[Entry] = []
    errors: list[tuple[str, EntryError]] = []
    for path in entry_paths(project, ledger):
        try:
            text = read_text(project.root, path)
            entries.append(parse_entry(text, path, ledger.register, ledger.extra_keys))
        except EntryError as error:
            errors.append((path, error))
    return sorted(entries, key=lambda entry: entry.number), errors


def load_entries(project: Project, ledger: Ledger) -> list[Entry]:
    """Every entry, by number; the first entry that does not parse is raised."""
    entries, errors = read_entries(project, ledger)
    if errors:
        raise errors[0][1]
    return entries
