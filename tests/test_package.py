"""The package as a whole: its version, its entry point, and two rules over its source."""

from __future__ import annotations

import ast
import json
import os
import subprocess
import sys
from collections.abc import Callable, Iterator
from pathlib import Path

from conftest import Result

import snagbook

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "src" / "snagbook"

# Reaching for the terminal outside `cli` would bypass the one escaping output function.
OUTPUT_MODULES = {"logging", "warnings", "traceback"}
OUTPUT_ATTRIBUTES = {
    ("sys", "stdout"),
    ("sys", "stderr"),
    ("sys", "__stdout__"),
    ("sys", "__stderr__"),
    ("os", "write"),
}


def _modules() -> Iterator[tuple[Path, ast.Module]]:
    for path in sorted(SOURCE.rglob("*.py")):
        yield path, ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def _imported(tree: ast.Module) -> Iterator[tuple[str, str]]:
    """Every import in `tree` as (top-level module, imported name), a relative one as snagbook."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield alias.name.split(".")[0], ""
        elif isinstance(node, ast.ImportFrom):
            top = "snagbook" if node.level else (node.module or "").split(".")[0]
            for alias in node.names:
                yield top, alias.name


def _output_reaches(tree: ast.Module) -> Iterator[str]:
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id == "print":
            yield f"line {node.lineno}: print"
        elif (
            isinstance(node, ast.Attribute)
            and isinstance(node.value, ast.Name)
            and (node.value.id, node.attr) in OUTPUT_ATTRIBUTES
        ):
            yield f"line {node.lineno}: {node.value.id}.{node.attr}"
    for module, name in _imported(tree):
        if module in OUTPUT_MODULES or (module, name) in OUTPUT_ATTRIBUTES:
            yield f"import {module} {name}".rstrip()


def test_version_flag(run: Callable[..., Result]) -> None:
    result = run("--version")
    assert result == Result(0, f"snagbook {snagbook.__version__}\n", "")


def test_no_arguments_is_a_usage_error(run: Callable[..., Result]) -> None:
    result = run()
    assert result.code == 2
    assert result.out == ""
    assert "usage: snagbook" in result.err


def test_version_matches_plugin_manifest() -> None:
    manifest = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    assert manifest["version"] == snagbook.__version__


def test_source_imports_only_stdlib() -> None:
    allowed = sys.stdlib_module_names | {"snagbook"}
    outside = [
        f"{path.name}: {module}"
        for path, tree in _modules()
        for module, _ in _imported(tree)
        if module not in allowed
    ]
    assert outside == []


def test_only_cli_writes_output() -> None:
    reaches = [
        f"{path.name} {reach}"
        for path, tree in _modules()
        if path.name != "cli.py"
        for reach in _output_reaches(tree)
    ]
    assert reaches == []


def test_repo_fixture_is_isolated(repo: Path) -> None:
    assert Path.cwd() == repo
    assert Path(os.environ["HOME"]).parent == repo.parent
    top = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True, check=True
    )
    assert Path(top.stdout.strip()).resolve() == repo.resolve()
    # No identity in any config file: it comes from the environment alone.
    name = subprocess.run(
        ["git", "config", "user.name"], capture_output=True, text=True, check=False
    )
    assert name.returncode == 1
