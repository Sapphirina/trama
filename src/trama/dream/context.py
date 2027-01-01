"""What is pending and the context of one dream round.

An entry file is an entry not yet dreamed, so a day is pending when it is before today and
still has entry files. Preparing a day reads the repository at one revision and gathers
everything the model needs, and nothing else: the entries to learn from, the entries of the
day already dreamed, the entries they correct, the context files and every note.
"""

import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, TypedDict, TypeIs

from trama.config import CONTEXT, FORMAT, Config, DreamSettings
from trama.journal.add import read_journal
from trama.journal.entries import Entry, entries
from trama.journal.layout import JOURNAL, journal_file
from trama.knowledge import read_notes
from trama.memory.status import bounded_entries
from trama.paths import inside


class DreamError(ValueError):
    """A dream round that cannot be prepared, answered or applied as asked."""


def is_entry_file(entry: Entry) -> bool:
    """Whether entry is still in its own file, that is, not yet dreamed."""
    found = journal_file(entry.path.removeprefix(f"{JOURNAL.as_posix()}/"), entry.path)
    return found is not None and found.layout == "entry"


def pending(found: list[Entry], today: date) -> list[date]:
    """The days before today that still have entry files, oldest first."""
    return sorted({entry.day for entry in found if entry.day < today and is_entry_file(entry)})


def backlog_alarm(days: list[date], settings: DreamSettings) -> bool:
    """Whether the pending days reach dream.backlog_alarm."""
    return len(days) >= settings.backlog_alarm


def round_day(found: Callable[[], list[Entry]], today: date, day: date | None) -> date:
    """The day a round dreams: day, or else the oldest pending one. Today is never dreamed.

    found loads the Journal's entries, and is called only when day is None.
    """
    if day is None:
        days = pending(found(), today)
        if not days:
            raise DreamError("no pending day")
        day = days[0]
    if day >= today:
        raise DreamError(f"only a day that has ended can be dreamed, and {day} has not ended")
    return day


def revision(root: Path) -> str:
    """The commit the working tree at root was checked out from."""
    try:
        result = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--verify", "HEAD"],
            check=True,
            capture_output=True,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError) as error:
        raise DreamError(f"the dream needs a git repository at {root}") from error
    return result.stdout.strip()


class EntryItem(TypedDict):
    """A Journal entry as the round shows it."""

    id: str
    path: str
    text: str


class LearnedEntry(EntryItem):
    """An entry to learn from; closes says whether the round closes its file."""

    closes: bool


class TextFile(TypedDict):
    """A context file without a limit, read whole."""

    path: str
    limit: None
    text: str


class BoundedFile(TypedDict):
    """A bounded context file, as its numbered entries."""

    path: str
    limit: int
    entries: list[str]


type ContextRow = TextFile | BoundedFile


def is_bounded(row: ContextRow) -> TypeIs[BoundedFile]:
    """Whether a context file of the round has a limit, and so entries."""
    return row["limit"] is not None


class NoteItem(TypedDict):
    """A KnowledgeDB note, as the round shows it."""

    id: str
    text: str


class RoundData(TypedDict):
    """The JSON of a round: what `trama dream prepare` prints and the model reads."""

    format: int
    day: str
    revision: str
    entries: list[LearnedEntry]
    dreamed: list[EntryItem]
    corrected: list[EntryItem]
    context: list[ContextRow]
    notes: list[NoteItem]
    prompt: str | None


@dataclass(frozen=True, slots=True)
class Round:
    """The context of one round, as the model reads it and as apply checks it."""

    data: RoundData

    @property
    def day(self) -> date:
        """The day the round closes."""
        return date.fromisoformat(self.data["day"])

    @property
    def bounded(self) -> list[BoundedFile]:
        """The bounded context files, in reading order."""
        return [row for row in self.data["context"] if is_bounded(row)]

    @property
    def closing(self) -> list[str]:
        """The entry files this round reads and will close."""
        return [item["path"] for item in self.data["entries"] if item["closes"]]


def _texts(value: Any, keys: tuple[str, ...]) -> bool:
    return isinstance(value, dict) and all(isinstance(value.get(key), str) for key in keys)


def _context_row(row: Any) -> bool:
    if not _texts(row, ("path",)) or "limit" not in row:
        return False
    limit = row["limit"]
    if limit is None:
        return isinstance(row.get("text"), str)
    entries = row.get("entries")
    return (
        isinstance(limit, int)
        and not isinstance(limit, bool)
        and isinstance(entries, list)
        and all(isinstance(item, str) for item in entries)
    )


def _not_prepared(what: str) -> DreamError:
    return DreamError(f"the context is not that of a trama dream prepare: {what}")


_ITEM_KEYS = {
    "entries": ("id", "path", "text"),
    "dreamed": ("id", "path", "text"),
    "corrected": ("id", "path", "text"),
    "notes": ("id", "text"),
}


def _check_items(data: dict[str, Any]) -> None:
    """The entries, the notes and the context files of a round's JSON have their shape."""
    for name, keys in _ITEM_KEYS.items():
        items = data.get(name)
        if not isinstance(items, list) or not all(_texts(item, keys) for item in items):
            raise _not_prepared(f"{name} is a list of objects with {', '.join(keys)}")
    if not all(isinstance(item.get("closes"), bool) for item in data["entries"]):
        raise _not_prepared("every item of entries has closes")
    context = data.get("context")
    if not isinstance(context, list) or not all(_context_row(row) for row in context):
        raise _not_prepared("context is the list of the context files")
    if [(row["path"], row["limit"]) for row in context] != [(f.path, f.limit) for f in CONTEXT]:
        raise _not_prepared("context has the context files of the format, with their limits")


def read_round(data: Any) -> Round:
    """The round in data, the JSON that `trama dream prepare` printed, checked for its shape.

    Raises:
        DreamError: data is not the JSON of a prepare of this format.
    """
    if not isinstance(data, dict):
        raise _not_prepared("not a JSON object")
    if data.get("format") != FORMAT:
        raise _not_prepared(f"format must be {FORMAT}")
    if not _texts(data, ("day", "revision")):
        raise _not_prepared("day and revision are texts")
    try:
        date.fromisoformat(data["day"])
    except ValueError:
        raise _not_prepared(f"day is not a date: {data['day']}") from None
    _check_items(data)
    if data.get("prompt") is not None and not isinstance(data["prompt"], str):
        raise _not_prepared("prompt is a text")
    return Round(data)


def _entry(entry: Entry) -> EntryItem:
    return {"id": entry.id, "path": entry.path, "text": entry.text}


def _learned(entry: Entry, *, closes: bool) -> LearnedEntry:
    return {"id": entry.id, "path": entry.path, "text": entry.text, "closes": closes}


def prepare(root: Path, config: Config, day: date, *, again: bool = False) -> Round:
    """The context of the round of day at the revision checked out under root.

    Without again, the entries to learn from are the entry files of day. With again, they
    are every entry of day, so a day already dreamed can be dreamed once more.
    """
    found = entries(read_journal(root))
    of_day = [entry for entry in found if entry.day == day]
    new = [entry for entry in of_day if is_entry_file(entry)]
    dreamed = [entry for entry in of_day if not is_entry_file(entry)]
    if not new and not again:
        raise DreamError(f"day {day} has no entries to dream")
    if not of_day:
        raise DreamError(f"day {day} has no entries")
    learn = [_learned(entry, closes=True) for entry in new]
    if again:
        learn = [_learned(entry, closes=False) for entry in dreamed] + learn
        dreamed = []
    by_id = {entry.id: entry for entry in found}
    corrected = {
        entry.header.fixes: by_id[entry.header.fixes]
        for entry in (new if not again else of_day)
        if entry.header and entry.header.fixes in by_id
    }
    context: list[ContextRow] = []
    for item in config.context:
        path = inside(root, item.path)
        text = path.read_text(encoding="utf-8") if path.is_file() else ""
        if item.limit is None:
            context.append({"path": item.path, "limit": None, "text": text})
        else:
            context.append(
                {"path": item.path, "limit": item.limit, "entries": list(bounded_entries(text))}
            )
    prompt_path = config.dream.prompt
    prompt = inside(root, prompt_path).read_text(encoding="utf-8") if prompt_path else None
    data: RoundData = {
        "format": FORMAT,
        "day": day.isoformat(),
        "revision": revision(root),
        "entries": learn,
        "dreamed": [_entry(entry) for entry in dreamed],
        "corrected": [_entry(entry) for entry in corrected.values()],
        "context": context,
        "notes": [{"id": note, "text": text} for note, text in read_notes(root).items()],
        "prompt": prompt,
    }
    return Round(data)
