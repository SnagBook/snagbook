"""snagbook: bugs and tech debt as plain Markdown files in a repository."""

from pathlib import Path

from snagbook.project import load_entries as _load_entries
from snagbook.project import load_project as _load_project
from snagbook.registers import Entry

__version__ = "0.2.1"
__all__ = ["Entry", "__version__", "load_entries"]


def load_entries(register: str, start: Path | None = None) -> list[Entry]:
    """Every entry of `register` ("bugs" or "debt") of the project around `start`, the working
    directory by default; an entry that does not parse is raised. The one public Python API, for
    a project's own scripts."""
    project = _load_project(start)
    return _load_entries(project, project.ledgers[register])
