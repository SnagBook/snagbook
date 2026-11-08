"""The repository gate: nothing a word list names may reach this repository.

    gate.py LIST... [--text FILE]...
    gate.py --prove LIST...

A list is one `pattern<TAB>sample` per line; each pattern is a Python regular expression, matched
case-insensitively. The gate reads every tracked file in the working tree, every ref's name, the
messages, authors and patches of every commit any ref reaches, and each `--text` file, such as a
pull request's body. A list exempts only itself and `LICENSE`, by path, in the tree and in patches;
messages are read from every commit. A missing or empty list is a failure, never a pass.

`--prove` seeds each line's sample into a throwaway repository three ways, in the tree, in history
only, and in a commit message only (in swapped case), and requires a failure each time; a clean
repository holding the list must pass, and an empty list must be refused. For each list it also
seeds the first sample as a hit in the second list given, which must be caught, and as a hit in a
real run of this file, which must exit non-zero.

A match is reported by where it is and by the list line, never by the matched text.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

EXEMPT = "LICENSE"
PATCHES = ("-p", "-m", "--text", "--no-renames", "--no-ext-diff", "--no-textconv", "--no-color")
Word = tuple[int, re.Pattern[str], str]


class Refused(Exception):
    """An input the gate cannot judge: it proves nothing, so it never passes."""


def git(top: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "--no-replace-objects", "-c", "core.quotePath=false", *args],
        cwd=top,
        capture_output=True,
        stdin=subprocess.DEVNULL,
        timeout=120,
        check=False,
    )
    if done.returncode:
        message = done.stderr.decode("utf-8", "replace").strip()
        raise Refused(f"git {args[0]} failed: {message!r}")
    return done.stdout.decode("utf-8", "replace")


def read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise Refused(f"{path}: cannot be read ({type(error).__name__})") from error


def load(path: Path) -> list[Word]:
    words: list[Word] = []
    for number, line in enumerate(read(path).splitlines(), start=1):
        pattern, tab, sample = line.partition("\t")
        if not (pattern and tab and sample):
            raise Refused(f"{path}:{number}: expected `pattern<TAB>sample`")
        try:
            compiled = re.compile(pattern, re.IGNORECASE)
        except re.error as error:
            raise Refused(f"{path}:{number}: not a regular expression ({error})") from error
        if not compiled.search(sample):
            raise Refused(f"{path}:{number}: the sample does not match its own pattern")
        words.append((number, compiled, sample))
    if not words:
        raise Refused(f"{path}: the list is empty")
    return words


def exempt_paths(top: Path, listed: Path) -> list[str]:
    """`LICENSE`, and the list itself when it lives in this repository."""
    own = listed.resolve()
    if own.is_relative_to(top):
        return [EXEMPT, own.relative_to(top).as_posix()]
    return [EXEMPT]


def tree(top: Path, exempt: list[str]) -> list[tuple[str, str]]:
    sources = []
    for name in git(top, "ls-files", "-z").split("\0"):
        if not name or name in exempt:
            continue
        path = top / name
        if path.is_symlink():
            content = os.readlink(path)
        elif path.is_file():
            content = path.read_bytes().decode("utf-8", "replace")
        else:
            content = ""
        sources.append((f"tree {name!r}", f"{name}\n{content}"))
    return sources


def readable_refs(top: Path) -> list[str]:
    """Every ref, and `HEAD` when it names a commit."""
    refs = git(top, "for-each-ref", "--format=%(refname)").split()
    try:
        git(top, "rev-parse", "--verify", "--quiet", "HEAD^{commit}")
    except Refused:  # an unborn branch
        return refs
    return [*refs, "HEAD"]


def history(top: Path, refs: list[str], exempt: list[str]) -> list[tuple[str, str]]:
    if not refs:
        return []
    sources = [(f"ref name {ref!r}", ref) for ref in refs if ref != "HEAD"]
    log = git(top, "log", "--format=%x00%H%n%an <%ae>%n%cn <%ce>%n%B", *refs, "--")
    sources += [(f"message of {chunk[:40]}", chunk) for chunk in log.split("\0") if chunk]
    excluded = [":(top)", *(f":(top,literal,exclude){path}" for path in exempt)]
    patches = git(
        top, "-c", "log.showRoot=true", "log", *PATCHES, "--format=%x00%H", *refs, "--", *excluded
    )
    sources += [(f"patch of {chunk[:40]}", chunk) for chunk in patches.split("\0") if chunk]
    return sources


def find(top: Path, lists: list[Path], texts: list[Path]) -> list[str]:
    """Every failure in the repository at `top`: one line per match, each naming where."""
    top = top.resolve()
    loaded = [(listed, load(listed)) for listed in lists]
    extra = [(f"text {str(text)!r}", read(text)) for text in texts]
    refs = readable_refs(top)
    failures = []
    for listed, words in loaded:
        exempt = exempt_paths(top, listed)
        sources = [*tree(top, exempt), *history(top, refs, exempt), *extra]
        for where, content in sources:
            for number, pattern, _ in words:
                if pattern.search(content):
                    failures.append(f"{where}: matches {listed}:{number}")
    return failures


def seeded(scratch: Path, listed: Path) -> Path:
    """A fresh repository whose one commit holds the list, as `words.tsv`."""
    top = Path(scratch, f"r{len(list(scratch.iterdir()))}")
    git(scratch, "init", "-q", "--initial-branch=main", str(top))
    (top / "words.tsv").write_bytes(listed.read_bytes())
    git(top, "add", "words.tsv")
    git(top, "commit", "-q", "-m", "start")
    return top


def caught(top: Path, number: int) -> bool:
    failures = find(top, [top / "words.tsv"], [])
    return any(failure.endswith(f"words.tsv:{number}") for failure in failures)


def prove_second_list(scratch: Path, listed: Path, number: int, sample: str) -> list[str]:
    """The sample seeded as a hit only the second list given can name."""
    first = scratch / "first.tsv"
    first.write_text("never-in-a-seed\tnever-in-a-seed\n", encoding="utf-8")
    top = seeded(scratch, listed)
    (top / "seed.txt").write_text(sample, encoding="utf-8")
    git(top, "add", "seed.txt")
    second = f"words.tsv:{number}"
    if any(failure.endswith(second) for failure in find(top, [first, top / "words.tsv"], [])):
        return []
    return [f"{listed}:{number}: a hit in the second list given passes"]


def prove_exit(scratch: Path, listed: Path, number: int, sample: str) -> list[str]:
    """The sample seeded as a hit, through a real run of this file: exit code and all."""
    top = seeded(scratch, listed)
    (top / "seed.txt").write_text(sample, encoding="utf-8")
    git(top, "add", "seed.txt")
    done = subprocess.run(
        [sys.executable, "-I", __file__, "words.tsv"],
        cwd=top,
        capture_output=True,
        stdin=subprocess.DEVNULL,
        timeout=120,
        check=False,
    )
    return [] if done.returncode == 1 else [f"{listed}:{number}: a hit exits {done.returncode}"]


def prove(lists: list[Path]) -> list[str]:
    """Why the gate cannot be trusted with these lists, or nothing."""
    problems = []
    with tempfile.TemporaryDirectory() as directory:
        scratch = Path(directory)
        (scratch / "home").mkdir()
        os.environ.update(
            HOME=str(scratch / "home"),
            GIT_CONFIG_GLOBAL=os.devnull,
            GIT_CONFIG_NOSYSTEM="1",
            GIT_AUTHOR_NAME="Gate",
            GIT_AUTHOR_EMAIL="gate@example.invalid",
            GIT_COMMITTER_NAME="Gate",
            GIT_COMMITTER_EMAIL="gate@example.invalid",
        )
        (scratch / "empty.tsv").write_bytes(b"")
        try:
            load(scratch / "empty.tsv")
            problems.append("an empty list loads")
        except Refused:
            pass
        for listed in lists:
            words = load(listed)
            top = seeded(scratch, listed)
            if find(top, [top / "words.tsv"], []):
                problems.append(f"{listed}: a clean repository holding the list fails")
            for number, _, sample in words:
                top = seeded(scratch, listed)
                (top / "seed.txt").write_text(sample, encoding="utf-8")
                git(top, "add", "seed.txt")
                if not caught(top, number):
                    problems.append(f"{listed}:{number}: the sample in the tree passes")
                git(top, "commit", "-q", "-m", "seed")
                git(top, "rm", "-q", "seed.txt")
                git(top, "commit", "-q", "-m", "unseed")
                if not caught(top, number):
                    problems.append(f"{listed}:{number}: the sample in history passes")
                top = seeded(scratch, listed)
                git(top, "commit", "-q", "--allow-empty", "-m", f"note {sample.swapcase()}")
                if not caught(top, number):
                    problems.append(f"{listed}:{number}: the sample in a message passes")
            number, _, sample = words[0]
            problems += prove_second_list(scratch, listed, number, sample)
            problems += prove_exit(scratch, listed, number, sample)
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="gate.py")
    parser.add_argument("lists", nargs="+", type=Path)
    parser.add_argument("--text", action="append", default=[], type=Path)
    parser.add_argument("--prove", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.prove:
            # Not the hit path below: a broken one must not also silence the proof that says so.
            if problems := prove(args.lists):
                raise Refused("the proof failed: " + "; ".join(problems))
            print("gate: proved", file=sys.stderr)
            return 0
        top = Path(git(Path.cwd(), "rev-parse", "--show-toplevel").strip())
        failures = find(top, args.lists, args.text)
    except Refused as refusal:
        print(f"gate: refused: {refusal}", file=sys.stderr)
        return 2
    for failure in failures:
        print(f"gate: {failure}", file=sys.stderr)
    if failures:
        return 1
    print("gate: ok", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
