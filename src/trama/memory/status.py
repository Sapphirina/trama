"""The size of the context files and the entries of the bounded ones.

Every wake-up loads the four context files fixed in config.CONTEXT. A file with a limit is
bounded memory: short entries separated by a line holding only "§", within a character
limit counted with len(), not in bytes. Above 80% of the limit, entries are consolidated
before new ones are added.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from trama.config import ContextFile
from trama.paths import inside

CONSOLIDATE_ABOVE = 0.8
SEPARATOR = "§"
_SEPARATOR_LINE = re.compile(rf"^{SEPARATOR}$", re.MULTILINE)


@dataclass(frozen=True, slots=True)
class FileStatus:
    """One context file: its size in characters and, when bounded, its limit and entries."""

    name: str
    exists: bool
    size: int
    limit: int | None = None
    entries: tuple[str, ...] = ()
    empty: int = 0

    @property
    def used(self) -> float | None:
        """The share of the limit in use, or None for a file without a limit."""
        return self.size / self.limit if self.limit else None

    @property
    def crowded(self) -> bool:
        """Whether the file uses more than CONSOLIDATE_ABOVE of its limit, time to consolidate."""
        return self.used is not None and self.used > CONSOLIDATE_ABOVE

    @property
    def problems(self) -> list[str]:
        """What breaks the format of a bounded file: over its limit, or an empty entry."""
        found = []
        if self.limit is not None and self.size > self.limit:
            found.append(f"{self.name}: {self.size} characters, above the limit of {self.limit}")
        if self.empty:
            found.append(f"{self.name}: {self.empty} empty entries between separators")
        return found


def bounded_entries(text: str) -> tuple[str, ...]:
    """The entries of a bounded file, in file order, numbered from 1 by their position."""
    return tuple(item.strip() for item in _SEPARATOR_LINE.split(text) if item.strip())


def empty_entries(text: str) -> int:
    """How many entries of a non-empty bounded file are blank, as two separators in a row."""
    if not text.strip():
        return 0
    return sum(1 for item in _SEPARATOR_LINE.split(text) if not item.strip())


def bounded_text(entries: Iterable[str]) -> str:
    """The text of a bounded file holding entries, in order."""
    return f"\n{SEPARATOR}\n".join(entry.strip() for entry in entries) + "\n"


def status(root: Path, context: Iterable[ContextFile]) -> list[FileStatus]:
    """The status of each context file under root, in the order a wake-up reads them."""
    found = []
    for item in context:
        path = inside(root, item.path)
        if not path.is_file():
            found.append(FileStatus(item.path, exists=False, size=0, limit=item.limit))
            continue
        text = path.read_text(encoding="utf-8")
        bounded = item.limit is not None
        found.append(
            FileStatus(
                item.path,
                exists=True,
                size=len(text),
                limit=item.limit,
                entries=bounded_entries(text) if bounded else (),
                empty=empty_entries(text) if bounded else 0,
            )
        )
    return found


def missing_bounded(found: list[FileStatus]) -> list[str]:
    """The bounded context files that do not exist."""
    return [item.name for item in found if item.limit is not None and not item.exists]


def render(found: list[FileStatus]) -> str:
    """A plain-text report: one line per file, then the numbered entries of the bounded ones."""
    lines = []
    for item in found:
        if not item.exists:
            lines.append(f"{item.name}: missing")
            continue
        line = f"{item.name}: {item.size} characters"
        if item.limit is not None and item.used is not None:
            line += f" of {item.limit} ({item.used:.0%}), {len(item.entries)} entries"
            if item.crowded:
                line += f"; above {CONSOLIDATE_ABOVE:.0%}, consolidate before adding"
        lines.append(line)
        lines += [f"  [{n}] {entry}" for n, entry in enumerate(item.entries, 1)]
    return "\n".join(lines)
