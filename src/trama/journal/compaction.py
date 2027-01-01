"""Close a day: append some of its entry files to the day file, byte for byte.

An entry file (YYYY/MM/DD/*.md) is an entry not yet dreamed; the day file
(YYYY/MM/YYYY-MM-DD.md) holds the entries already dreamed. The dream closes exactly the
entry files it read, so an entry that arrives while it runs stays as a file for the next
round. Closing only appends: the day file grows at its end, separated by a blank line, and
every entry keeps its text, and so its id, unchanged.
"""

from collections import Counter
from collections.abc import Iterable, Mapping
from datetime import date

from trama.journal.layout import (
    JOURNAL,
    JournalError,
    entry_text,
    journal_entries,
    journal_file,
    split_lines,
)

_PREFIX = f"{JOURNAL.as_posix()}/"


class CompactionError(JournalError):
    """A close that would lose, add or alter text of the Journal."""


def day_path(day: date) -> str:
    """The repository path of the day file of day."""
    return f"{_PREFIX}{day:%Y/%m/%Y-%m-%d}.md"


def _piece(text: str) -> str:
    return text if text.endswith("\n") else text + "\n"


def _append(base: str, block: str) -> str:
    if not base:
        return block
    return base + ("\n" if base.endswith("\n") else "\n\n") + block


def _entries(path: str, text: str) -> Counter[tuple[date, str]]:
    found = journal_file(path.removeprefix(_PREFIX), path)
    if found is None:
        raise CompactionError(f"file outside the Journal format: {path}")
    lines = split_lines(text)
    return Counter(
        (entry.day, entry_text(lines, entry))
        for entry in journal_entries(path, lines, found, strict=True)
    )


def close(files: Mapping[str, str], paths: Iterable[str]) -> dict[str, str]:
    """The Journal after appending the entry files at paths to their day files.

    files maps each Journal path to its text. The entry files of one day are appended in
    name order, which is the order of their times.
    """
    state = dict(files)
    by_day: dict[date, list[str]] = {}
    for path in paths:
        where = journal_file(path.removeprefix(_PREFIX), path)
        if where is None or where.layout != "entry" or path not in state:
            raise CompactionError(f"not a Journal entry file: {path}")
        by_day.setdefault(where.day, []).append(path)
    for day, sources in sorted(by_day.items()):
        target = day_path(day)
        text = state.get(target, "")
        for source in sorted(sources):
            text = _append(text, _piece(state.pop(source)))
        state[target] = text
    check(files, state)
    return state


def check(before: Mapping[str, str], after: Mapping[str, str]) -> None:
    """Refuse a close that lost, added or altered any text of the Journal.

    Every file that stays only grows at its end, and the Journal holds the same entries,
    on the same days, read strictly, before and after.
    """
    for path, text in before.items():
        if path in after and not after[path].startswith(text):
            raise CompactionError(f"closing changed the content of {path}")
    sides = [Counter[tuple[date, str]](), Counter[tuple[date, str]]()]
    for side, tree in enumerate((before, after)):
        for path, text in tree.items():
            sides[side] += _entries(path, text)
    if sides[0] != sides[1]:
        raise CompactionError("closing changed the Journal entries")
