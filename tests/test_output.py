"""The one output path and the exit codes: every Cc and Cf character escaped, one line per `emit`,
argparse's messages included, and a console that cannot encode a dash does not crash."""

from __future__ import annotations

import io
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from conftest import Result

from snagbook import __version__, cli, index
from snagbook.cli import emit
from snagbook.project import Unfinished

Run = Callable[..., Result]


@pytest.mark.parametrize(
    ("raw", "shown"),
    [
        ("\x1b", "\\x1b"),
        ("\r", "\\r"),
        ("\n", "\\n"),
        ("\t", "\\t"),
        ("\x00", "\\x00"),
        ("\x9b", "\\x9b"),
        ("\u202e", "\\u202e"),
        ("\u200b", "\\u200b"),
        ("\ufeff", "\\ufeff"),
    ],
)
def test_emit_escapes_every_control_and_format_character(raw: str, shown: str) -> None:
    stream = io.StringIO()
    emit(f"a{raw}b", stream=stream)
    assert stream.getvalue() == f"a{shown}b\n"


def test_emit_keeps_printable_text() -> None:
    stream = io.StringIO()
    emit("a title \u2014 \u00e9 \u4e2d | \\ `x`", stream=stream)
    assert stream.getvalue() == "a title \u2014 \u00e9 \u4e2d | \\ `x`\n"


def test_emit_writes_to_stdout_by_default(capsys: pytest.CaptureFixture[str]) -> None:
    emit("hello")
    assert capsys.readouterr() == ("hello\n", "")


def test_a_name_carrying_a_newline_stays_on_one_line() -> None:
    stream = io.StringIO()
    emit("docs/bugs/x\n::error file=a::b.md: refused", stream=stream)
    assert stream.getvalue().splitlines() == ["docs/bugs/x\\n::error file=a::b.md: refused"]


def test_an_argument_carrying_a_newline_stays_on_one_line(run: Run) -> None:
    result = run("bugs", "index", "x\n::error")
    assert result.code == 2
    assert not any(line.startswith("::error") for line in result.err.splitlines())
    assert "x\\n::error" in result.err


def test_argparse_messages_are_escaped(run: Run) -> None:
    result = run("bugs", "index", "--bad\x1b]0;x\x07")
    assert result.code == 2
    assert result.out == ""
    assert "\x1b" not in result.err
    assert "\x07" not in result.err
    assert "unrecognized arguments: --bad\\x1b]0;x\\x07\n" in result.err


def test_help_goes_to_stdout_uncoloured(run: Run, monkeypatch: pytest.MonkeyPatch) -> None:
    # Python 3.14 colours help when the environment asks; emit would show the codes escaped.
    monkeypatch.setenv("PYTHON_COLORS", "1")
    monkeypatch.setenv("FORCE_COLOR", "1")
    monkeypatch.delenv("NO_COLOR", raising=False)
    result = run("bugs", "--help")
    assert result.code == 0
    assert result.out.startswith("usage: snagbook bugs")
    assert "\\x1b" not in result.out
    assert result.err == ""


def test_every_argparse_message_goes_through_emit(
    run: Run, monkeypatch: pytest.MonkeyPatch
) -> None:
    lines: list[str] = []

    def record(text: str, *, stream: object = None) -> None:
        lines.append(text)

    monkeypatch.setattr(cli, "emit", record)
    for argv in (("--help",), ("--version",), ("bugs",)):
        result = run(*argv)
        assert (result.out, result.err) == ("", "")
    assert lines[0] == "usage: snagbook [-h] [--version] {bugs} ..."
    assert f"snagbook {__version__}" in lines
    assert "snagbook bugs: error: the following arguments are required: command" in lines


def test_an_ascii_console_does_not_crash_on_a_dash(monkeypatch: pytest.MonkeyPatch) -> None:
    stream = io.TextIOWrapper(io.BytesIO(), encoding="ascii")
    monkeypatch.setattr(sys, "stderr", stream)
    assert cli.main(["bugs", "\u2014"]) == 2
    stream.flush()
    assert "'\u2014'".encode() in stream.buffer.getvalue()


def test_a_stream_that_is_not_a_text_file_is_written_as_it_is(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stream = io.StringIO()
    monkeypatch.setattr(sys, "stdout", stream)
    assert cli.main(["--version"]) == 0
    assert stream.getvalue() == f"snagbook {__version__}\n"


def test_an_internal_error_is_one_escaped_line_and_exit_2(
    repo: Path, run: Run, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*_: Any) -> bool:
        raise RuntimeError("first\nsecond\x1b")

    monkeypatch.setattr(index, "regenerate", broken)
    assert run("bugs", "index") == Result(
        2, "", "snagbook: internal error: RuntimeError: first\\nsecond\\x1b\n"
    )


def test_unfinished_work_exits_1(repo: Path, run: Run, monkeypatch: pytest.MonkeyPatch) -> None:
    def unfinished(*_: Any) -> bool:
        raise Unfinished("the entry is filed; run `snagbook bugs index`")

    monkeypatch.setattr(index, "regenerate", unfinished)
    assert run("bugs", "index") == Result(
        1, "", "snagbook: the entry is filed; run `snagbook bugs index`\n"
    )


def test_a_refusal_exits_2(tmp_path: Path, run: Run, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    assert run("bugs", "index") == Result(2, "", "snagbook: not inside a git work tree\n")
