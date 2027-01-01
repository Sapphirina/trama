"""Look entries up in the Journal: by day, from a day on, or by id."""

from collections.abc import Iterable, Sequence
from datetime import date

from trama.journal.entries import Entry, EntryError


def in_order(found: Iterable[Entry]) -> list[Entry]:
    """Entries by day, then by time (untimed ones first), then by id."""
    return sorted(found, key=lambda entry: (entry.day, entry.title.clock or "", entry.id))


def between(
    found: Iterable[Entry], *, first: date | None = None, only: date | None = None
) -> list[Entry]:
    """The entries of one day (only), or of first and the days after it, in order."""
    return in_order(
        entry
        for entry in found
        if (only is None or entry.day == only) and (first is None or entry.day >= first)
    )


def by_ids(found: Iterable[Entry], ids: Sequence[str]) -> list[Entry]:
    """The entries with these ids, in the order asked; an error names every missing id."""
    known = {entry.id: entry for entry in found}
    missing = [identifier for identifier in ids if identifier not in known]
    if missing:
        raise EntryError(f"no entry with the id {', '.join(missing)}")
    return [known[identifier] for identifier in ids]
