"""The KnowledgeDB: one Markdown note per subject, memory/knowledge/<id>.md."""

import re
from pathlib import Path

from trama.config import DESCRIPTIONS
from trama.paths import inside

KNOWLEDGE = Path("memory/knowledge")
NOTE_ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")


def read_notes(root: Path) -> dict[str, str]:
    """The notes under root, by id. README.md and TEMPLATE.md describe the notes."""
    directory = inside(root, KNOWLEDGE)
    if not directory.is_dir():
        return {}
    return {
        path.stem: path.read_text(encoding="utf-8")
        for path in sorted(directory.glob("*.md"))
        if path.is_file() and not path.is_symlink() and path.name not in DESCRIPTIONS
    }
