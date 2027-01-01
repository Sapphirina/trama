"""The gate: a change reaches main only as the kind of write its caller expects.

There are two kinds. An entry adds one Journal file (see trama.journal.check). A
dream round closes the entry files it read into their day, writes its report and changes
only the KnowledgeDB and the bounded context files. The gate reads git objects only, and
its settings come from the base, so the change cannot loosen the rules it is checked by.
"""

import re
from dataclasses import dataclass
from datetime import date, datetime

from trama.config import Config
from trama.dream.apply import DREAMS
from trama.git import REGULAR, Change, Repository
from trama.journal.compaction import close, day_path
from trama.journal.entries import citations, entries
from trama.journal.layout import JOURNAL, journal_file
from trama.knowledge import KNOWLEDGE, NOTE_ID

_REPORT = re.compile(rf"{re.escape(DREAMS.as_posix())}/(\d{{4}}-\d{{2}}-\d{{2}})\.md")
_NOTE = re.compile(rf"{re.escape(KNOWLEDGE.as_posix())}/(?P<id>[^/]+)\.md")
_REPORT_HEADER = re.compile(r"<!-- dream day=(\S+) revision=[0-9a-f]{40} format=1 -->")
_PREFIX = f"{JOURNAL.as_posix()}/"


class GateError(ValueError):
    """A change that is not the kind of write it was expected to be."""


@dataclass(frozen=True, slots=True)
class DreamRound:
    """A dream round the gate accepted: its day and the entries it closed."""

    day: date
    closed: tuple[str, ...]


def _regular(change: Change) -> None:
    if change.mode != REGULAR:
        raise GateError(f"{change.path} must be a regular file")


def _report(changes: list[Change], today: date) -> tuple[Change, date]:
    reports = [(change, _REPORT.fullmatch(change.path)) for change in changes]
    found = [(change, match) for change, match in reports if match]
    if len(found) != 1:
        raise GateError(f"a dream round writes one report, and this one writes {len(found)}")
    change, match = found[0]
    if change.status not in ("A", "M"):
        raise GateError(f"the report only grows: {change.path}")
    _regular(change)
    day = date.fromisoformat(match.group(1))
    if day >= today:
        raise GateError(f"only a day that has ended is dreamed, and {day} has not ended")
    return change, day


class _Citations:
    """Checks that the ids a text cites name entries at head; reads that Journal once."""

    __slots__ = ("_head", "_known", "_repository")

    def __init__(self, repository: Repository, head: str) -> None:
        self._repository = repository
        self._head = head
        self._known: set[str] | None = None

    def check(self, path: str, text: str, before: str = "") -> list[str]:
        """The ids that text cites beyond those of before; each must name an entry at head."""
        new_ids = [cited for cited in citations(text) if cited not in citations(before)]
        if not new_ids:
            return []
        if self._known is None:
            self._known = {entry.id for entry in entries(self._repository.journal(self._head))}
        missing = [cited for cited in new_ids if cited not in self._known]
        if missing:
            raise GateError(f"{path} cites ids that do not exist: {', '.join(missing)}")
        return new_ids


@dataclass(frozen=True, slots=True)
class _DreamCheck:
    """The checks of one dream round of day, from start (the merge base) to head."""

    repository: Repository
    start: str
    head: str
    day: date
    bounded: dict[str, int | None]
    citations: _Citations

    def report_block(self, report: Change) -> str:
        """The block the round appends to its report, with the header of its day."""
        old = self.repository.read(self.start, report.path) if report.status == "M" else ""
        new = self.repository.read(self.head, report.path)
        if not new.startswith(old):
            raise GateError(f"the report only grows at the end: {report.path}")
        block = new[len(old) :]
        if _REPORT_HEADER.findall(block) != [self.day.isoformat()]:
            raise GateError(f"the report appends one block with the header of the day {self.day}")
        return block

    def journal(self, change: Change) -> bool:
        """Whether change closes an entry file of the day; False for the day file itself."""
        path = change.path
        where = journal_file(path.removeprefix(_PREFIX), path)
        if change.status == "D" and where and where.layout == "entry" and where.day == self.day:
            return True
        if path == day_path(self.day) and change.status in ("A", "M"):
            _regular(change)
            return False
        raise GateError(f"a dream round only closes loose files of {self.day}: {path}")

    def note(self, change: Change, note_id: str) -> None:
        if NOTE_ID.fullmatch(note_id) is None:
            raise GateError(f"not a KnowledgeDB note: {change.path}")
        if change.status == "D":
            return
        _regular(change)
        if not self.citations.check(change.path, self.repository.read(self.head, change.path)):
            raise GateError(f"the note does not cite the Journal as journal:<id>: {change.path}")

    def bounded_file(self, change: Change) -> None:
        _regular(change)
        path = change.path
        text = self.repository.read(self.head, path)
        self.citations.check(path, text, self.repository.read(self.start, path))
        size = len(text)
        limit = self.bounded[path]
        if limit is not None and size > limit:
            raise GateError(f"{path} has {size} characters, above the limit of {limit}")

    def closed(self, changes: list[Change], report: Change) -> list[str]:
        """The entry files the round closes; every other change must be allowed."""
        closed: list[str] = []
        day_file = False
        for change in changes:
            if change is report:
                continue
            note = _NOTE.fullmatch(change.path)
            if change.path.startswith(_PREFIX):
                if self.journal(change):
                    closed.append(change.path)
                else:
                    day_file = True
            elif note:
                self.note(change, note.group("id"))
            elif change.path in self.bounded and change.status == "M":
                self.bounded_file(change)
            else:
                raise GateError(f"a dream round does not change {change.path}")
        if bool(closed) != day_file:
            raise GateError(
                f"closing {self.day} removes the loose files and appends them to the day file"
            )
        return closed

    def closed_ids(self, closed: list[str]) -> tuple[str, ...]:
        """The ids of the closed entries, once the day file is exactly the close of them."""
        target = day_path(self.day)
        before = self.repository.journal(self.start)
        piece = {path: before[path] for path in closed}
        if target in before:
            piece[target] = before[target]
        expected = close(piece, closed)[target]
        if self.repository.read(self.head, target) != expected:
            raise GateError(
                f"{target} must be the day file with the loose files appended at the end"
            )
        return tuple(entry.id for entry in entries(piece) if entry.path in closed)


def check_dream(
    repository: Repository, base: str, head: str, now: datetime, config: Config
) -> DreamRound:
    """The dream round that head is, compared with its merge base with base.

    Args:
        repository: the git objects, read without a checkout.
        base: the branch the round goes to.
        head: the round's commit.
        now: the clock; the round's day ended before now's day in the Journal's time zone.
        config: the base's, never the head's.

    Returns:
        The round's day and the ids of the entries it closes.

    Raises:
        GateError: head is not exactly one dream round.
    """
    changes = repository.changes(base, head)
    start = repository.merge_base(base, head)
    report, day = _report(changes, now.astimezone(config.timezone).date())
    check = _DreamCheck(
        repository,
        start,
        head,
        day,
        {item.path: item.limit for item in config.bounded},
        _Citations(repository, head),
    )
    block = check.report_block(report)
    closed = check.closed(changes, report)
    ids = check.closed_ids(closed) if closed else ()
    check.citations.check(report.path, block)
    return DreamRound(day, ids)
