"""The records that recall searches: each KnowledgeDB note (L2) and each Journal entry (L3).

A note is one record whose id is its file name. A Journal entry is one record whose id is
its stable entry id, so a citation found by recall is the same journal:<id> the notes use,
whatever file the entry sits in. The index stamps exactly the files this module reads.
"""

import os
import stat
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Literal

from trama.config import DESCRIPTIONS
from trama.journal.entries import entries
from trama.journal.layout import JOURNAL
from trama.knowledge import KNOWLEDGE, NOTE_ID

type Level = Literal["L2", "L3"]

COLLECTIONS = (KNOWLEDGE, JOURNAL)


class RecallError(ValueError):
    """A search, an index or a collection that recall cannot use."""


@dataclass(frozen=True, slots=True)
class Record:
    """A searchable passage: its id, level, file and inclusive one-based line range."""

    id: str
    level: Level
    path: str
    first: int
    last: int
    text: str
    day: date | None = None


def _collection(root: Path, relative: Path) -> Path:
    directory = root / relative
    if not directory.exists() and not directory.is_symlink():
        raise RecallError(f"no {relative} in {root}: check --root")
    if directory.resolve(strict=True) != directory or not directory.is_dir():
        raise RecallError(f"the collection must be a directory without links: {relative}")
    return directory


def _raise(error: OSError) -> None:
    raise error


def source_files(root: Path) -> Iterator[tuple[Path, os.stat_result]]:
    """The regular Markdown files of every collection under root, in a stable order.

    README.md and TEMPLATE.md describe a collection and are skipped, as are symlinks.
    Scan errors propagate.
    """
    root = root.resolve(strict=True)
    for relative in COLLECTIONS:
        directory = _collection(root, relative)
        for parent, folders, names in directory.walk(on_error=_raise):
            folders.sort()
            for name in sorted(names):
                path = parent / name
                if path.suffix != ".md" or name in DESCRIPTIONS:
                    continue
                info = path.lstat()
                if stat.S_ISREG(info.st_mode):
                    yield path, info


def load_records(root: Path) -> dict[str, Record]:
    """Every note and every Journal entry under root, by id."""
    root = root.resolve(strict=True)
    records: dict[str, Record] = {}
    journal: dict[str, str] = {}
    prefix = f"{KNOWLEDGE.as_posix()}/"
    for path, _ in source_files(root):
        relative = path.relative_to(root).as_posix()
        text = path.read_text(encoding="utf-8")
        if not relative.startswith(prefix):
            journal[relative] = text
            continue
        if "/" in relative.removeprefix(prefix) or NOTE_ID.fullmatch(path.stem) is None:
            raise RecallError(f"invalid note id: {relative}")
        lines = text.splitlines()
        if lines:
            records[path.stem] = Record(
                path.stem, "L2", relative, 1, len(lines), "\n".join(lines).rstrip()
            )
    for entry in entries(journal):
        if entry.id in records:
            raise RecallError(f"repeated id in memory: {entry.id}")
        records[entry.id] = Record(
            entry.id, "L3", entry.path, entry.first + 1, entry.end, entry.text, entry.day
        )
    return records
