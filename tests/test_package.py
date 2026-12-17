"""The package as a whole: its version, its entry point, and two rules over its source."""

from __future__ import annotations

import ast
import json
import os
import sys
from collections.abc import Iterator
from pathlib import Path

from conftest import Result, Run, git, git_exit, refused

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


def test_version_flag(run: Run) -> None:
    result = run("--version")
    assert result == Result(0, f"snagbook {snagbook.__version__}\n", "")


def test_no_arguments_is_a_usage_error(run: Run) -> None:
    refused(run(), "usage: snagbook")


def _manifest(*parts: str) -> dict[str, object]:
    manifest: dict[str, object] = json.loads(ROOT.joinpath(*parts).read_text(encoding="utf-8"))
    return manifest


def test_version_matches_plugin_manifest() -> None:
    assert _manifest(".claude-plugin", "plugin.json")["version"] == snagbook.__version__


# GitHub Copilot and the awesome-copilot marketplace read plugin.json at the root, under the Agent
# Plugins 1.0.0 schema, which allows only these fields. Each field the two formats share must hold
# the same value in both files, or be absent from both; `extensions` is the root file's own.
AGENT_PLUGINS_SCHEMA = "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json"
AGENT_PLUGINS_FIELDS = {
    "$schema",
    "name",
    "version",
    "description",
    "author",
    "homepage",
    "repository",
    "license",
    "keywords",
    "extensions",
}
SHARED_FIELDS = AGENT_PLUGINS_FIELDS - {"$schema", "extensions"}


def test_agent_plugins_manifest_matches_plugin_manifest() -> None:
    agent = _manifest("plugin.json")
    claude = _manifest(".claude-plugin", "plugin.json")
    assert agent["$schema"] == AGENT_PLUGINS_SCHEMA
    assert set(agent) <= AGENT_PLUGINS_FIELDS
    assert {"name", "version", "description"} <= set(agent)
    assert {key: agent.get(key) for key in SHARED_FIELDS} == {
        key: claude.get(key) for key in SHARED_FIELDS
    }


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
    assert Path(git("rev-parse", "--show-toplevel").strip()).resolve() == repo.resolve()
    # No identity in any config file: it comes from the environment alone.
    assert git_exit("config", "user.name") == 1
