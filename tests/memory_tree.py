"""Test support: a minimal memory tree."""

from pathlib import Path

from trama.journal.layout import JOURNAL
from trama.knowledge import KNOWLEDGE

DAY = "2026-12-05"
JOURNAL_FILE = JOURNAL / "2026/12/2026-12-05.md"
MEMORY_FILE = Path("MEMORY.md")
USER_FILE = Path("USER.md")
NOTE_FILE = KNOWLEDGE / "bench.md"

# Short entries separated by a "§" line.
MEMORY_TEXT = "The agent is well.\n§\nRemember the lighthouse.\n"
USER_TEXT = "The user prefers blue.\n§\nListen before explaining.\n"
JOURNAL_TEXT = (
    "## Opening\n\nBlue lighthouse in the Journal.\n\n"
    "## Closing\n\nThe agent kept the lilac lighthouse.\n"
)
NOTE_TEXT = "Lilac lighthouse on the bench.\n"


def write_memory_tree(root: Path) -> Path:
    """Write MEMORY.md, USER.md, one knowledge note and one daily Journal file under root."""
    for relative, text in (
        (MEMORY_FILE, MEMORY_TEXT),
        (USER_FILE, USER_TEXT),
        (NOTE_FILE, NOTE_TEXT),
        (JOURNAL_FILE, JOURNAL_TEXT),
    ):
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root
