"""Answer a local search from the index when it matches the files, or from the files."""

from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Literal

from trama.memory.index import DATABASE, current_index, query_index
from trama.memory.records import Level, load_records
from trama.memory.search import Evidence, query_journal_days, search
from trama.paths import inside

type Backend = Literal["index", "files"]


@dataclass(frozen=True, slots=True)
class Recall:
    """The passages found, and how: from the index at a revision, or straight from the files."""

    backend: Backend
    revision: str | None
    hits: list[Evidence]


def level_of(*, knowledge: bool, journal: bool) -> Level | None:
    """The level that -l2 (knowledge) and -l3 (journal) ask for; both or neither is both."""
    if knowledge == journal:
        return None
    return "L2" if knowledge else "L3"


def recall(
    root: Path, text: str, *, level: Level | None = None, days: tuple[date, ...] = ()
) -> Recall:
    """Search the notes and the Journal under root.

    A stale or missing index is never an error here: the files are the source, so the
    search reads them, only more slowly. The index has no dates, so a search by day always
    reads the files.
    """
    if days:
        return Recall("files", None, query_journal_days(text, root, days, level=level))
    revision = current_index(root)
    if revision is not None:
        hits = query_index(text, inside(root, DATABASE), level=level, expected_revision=revision)
        return Recall("index", revision, hits)
    records = load_records(root)
    if level is not None:
        records = {key: record for key, record in records.items() if record.level == level}
    return Recall("files", None, search(text, records))
