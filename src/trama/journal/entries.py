"""Journal entries: their title, header and stable id, and the rules for a new entry.

A new entry is one file, YYYY/MM/DD/HHMM-slug.md:

    ## Title · HH:MM
    <!-- journal id=YYYY-MM-DD-HHMM-slug at=YYYY-MM-DDTHH:MM+00:00 by=who -->

    Text in the first person.

The header is an HTML comment, invisible when the Markdown is rendered, and the compaction
copies it byte for byte, so the id travels with the entry into the day file.
An entry written before headers existed gets the same kind of id, computed from its day
and title. See README.md.
"""

import logging
import re
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import PurePosixPath

from trama.config import Policy
from trama.journal.layout import (
    JOURNAL,
    JournalEntry,
    JournalError,
    JournalFile,
    entry_text,
    fence_left_open,
    journal_entries,
    journal_file,
    split_lines,
)

logger = logging.getLogger(__name__)

_TITLE = re.compile(r"## (?P<text>.*?\S)(?: · (?P<hour>[01]\d|2[0-3]):(?P<minute>[0-5]\d))?")
_HEADER = re.compile(r"<!-- journal (?P<fields>[^\s].*[^\s]) -->")
_FIELD = re.compile(r"(?P<name>[a-z]+)=(?P<value>\S+)")
_ID = re.compile(r"\d{4}-\d{2}-\d{2}-(?:\d{4}-)?[a-z0-9]+(?:-[a-z0-9]+)*(?:~\d+)?")
# A citation of an entry by its id, anywhere outside the Journal.
_CITATION = re.compile(rf"journal:({_ID.pattern})(?![a-z0-9~-])")
_AUTHOR = re.compile(r"[a-z0-9-]+(?:/[a-z0-9.-]+)?")
_KEY = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:@/+-]{0,127}")
_HEADER_FIELDS = ("id", "at", "by", "key", "fixes")
_SLUG_LENGTH = 60
# A new entry file: the title, the header, a blank line and at least one line of text.
_MIN_ENTRY_LINES = 4
# Clocks drift a little between the writer and the checker.
_CLOCK_SKEW = timedelta(minutes=5)


class EntryError(JournalError):
    """A Journal entry that breaks the format or repeats one already recorded."""


@dataclass(frozen=True, slots=True)
class Header:
    """The metadata line under the title of an entry written by `trama journal add`."""

    id: str
    at: datetime
    by: str
    key: str | None = None
    fixes: str | None = None

    def render(self) -> str:
        """The header as the line that goes under the title."""
        fields = [f"id={self.id}", f"at={self.at.isoformat(timespec='minutes')}", f"by={self.by}"]
        if self.key is not None:
            fields.append(f"key={self.key}")
        if self.fixes is not None:
            fields.append(f"fixes={self.fixes}")
        return f"<!-- journal {' '.join(fields)} -->"


@dataclass(frozen=True, slots=True)
class Title:
    """The "## " line of an entry: its text and, when known, its local time HH:MM."""

    text: str
    clock: str | None

    @property
    def hhmm(self) -> str | None:
        """The time of the title without the colon, as the entry file name starts."""
        return self.clock.replace(":", "") if self.clock else None


@dataclass(frozen=True, slots=True)
class Entry:
    """One entry of the Journal, wherever it sits now."""

    id: str
    day: date
    title: Title
    header: Header | None
    path: str
    first: int
    end: int
    text: str


def parse_title(line: str) -> Title | None:
    """The title in a '## ' line, with its time if it ends in '· HH:MM'; None for other lines."""
    if (match := _TITLE.fullmatch(line)) is None:
        return None
    hour, minute = match.group("hour"), match.group("minute")
    return Title(match.group("text"), f"{hour}:{minute}" if hour else None)


def parse_header(line: str) -> Header | None:
    """Read a header line; None when the line is not one, an error when it is malformed."""
    if not line.startswith("<!-- journal"):
        return None
    if (match := _HEADER.fullmatch(line)) is None:
        raise EntryError(f"header out of format: {line}")
    fields: dict[str, str] = {}
    for part in match.group("fields").split(" "):
        field = _FIELD.fullmatch(part)
        if field is None or field.group("name") not in _HEADER_FIELDS:
            raise EntryError(f"invalid field in the header: {part}")
        if field.group("name") in fields:
            raise EntryError(f"repeated field in the header: {field.group('name')}")
        fields[field.group("name")] = field.group("value")
    missing = [name for name in ("id", "at", "by") if name not in fields]
    if missing:
        raise EntryError(f"missing fields in the header: {', '.join(missing)}")
    try:
        at = datetime.fromisoformat(fields["at"])
    except ValueError:
        raise EntryError(f"invalid date and time in the header: {fields['at']}") from None
    header = Header(fields["id"], at, fields["by"], fields.get("key"), fields.get("fixes"))
    _check_header_values(header)
    return header


def _check_header_values(header: Header) -> None:
    if not _ID.fullmatch(header.id):
        raise EntryError(f"invalid id: {header.id}")
    if header.at.tzinfo is None:
        raise EntryError("the header time needs an offset, such as +00:00")
    if not _AUTHOR.fullmatch(header.by):
        raise EntryError(f"invalid author: {header.by}")
    if header.key is not None and not _KEY.fullmatch(header.key):
        raise EntryError(f"invalid key: {header.key}")
    if header.fixes is not None and not _ID.fullmatch(header.fixes):
        raise EntryError(f"errata for an invalid id: {header.fixes}")


def _recorded_header(path: str, line: str) -> Header | None:
    """The header of an entry already in the Journal, or None when it has none.

    A malformed header there reads as no header, so the entry gets its id from its title:
    one bad line in main must not stop every check, add and show. A new entry is still
    held to the format by check_new.
    """
    try:
        return parse_header(line)
    except EntryError as error:
        logger.warning("header ignored in %s: %s", path, error)
        return None


def slugify(text: str) -> str:
    """Lowercase ASCII words joined by hyphens, as in entry file names."""
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    words = re.findall(r"[a-z0-9]+", ascii_text.lower())
    slug = ""
    for word in words:
        candidate = f"{slug}-{word}" if slug else word
        if len(candidate) > _SLUG_LENGTH:
            break
        slug = candidate
    return slug or (words[0][:_SLUG_LENGTH] if words else "")


def title_id(day: date, title: Title, *, fallback: str | None = None) -> str:
    """The id of an entry from its day and title: YYYY-MM-DD-[HHMM-]slug.

    A title without letters or numbers is an error, unless a fallback slug is given.
    """
    slug = slugify(title.text) or fallback
    if not slug:
        raise EntryError(f"the title needs letters or digits: {title.text}")
    return "-".join(part for part in (day.isoformat(), title.hhmm, slug) if part)


@dataclass(frozen=True, slots=True)
class _Titled:
    """An entry found in a Journal file, before its id is known."""

    path: str
    rank: int
    lines: list[str]
    item: JournalEntry
    title: Title
    header: Header | None

    def order(self) -> tuple[date, int, str, int]:
        return self.item.day, self.rank, self.path, self.item.first


# The compaction appends the entry files of a day to the end of its day file, so ordering
# by day and then day file and entry files, unlike the path order, survives it.
_RANKS = {"day": 0, "entry": 1}


def _titled(files: Mapping[str, str]) -> list[_Titled]:
    """The titled entries of the Journal files, in path and line order."""
    prefix = f"{JOURNAL.as_posix()}/"
    titled: list[_Titled] = []
    for path in sorted(files):
        if not path.startswith(prefix):
            continue
        layout = journal_file(path.removeprefix(prefix), path)
        if layout is None:
            continue
        lines = split_lines(files[path])
        for item in journal_entries(path, lines, layout):
            title = parse_title(lines[item.first])
            if title is None:
                continue
            below = lines[item.first + 1] if item.first + 1 < item.end else ""
            header = _recorded_header(path, below)
            titled.append(_Titled(path, _RANKS[layout.layout], lines, item, title, header))
    return titled


def _header_ids(titled: list[_Titled]) -> set[str]:
    """The ids that headers give; two headers with the same id are an error."""
    headed: dict[str, str] = {}
    for found in titled:
        if found.header is not None:
            if found.header.id in headed:
                raise EntryError(
                    f"repeated id {found.header.id}: {headed[found.header.id]}, {found.path}"
                )
            headed[found.header.id] = found.path
    return set(headed)


def _identifiers(titled: list[_Titled]) -> dict[int, str]:
    """The id of each titled entry, by its index, with "~2", "~3" for repeated title ids."""
    identifiers: dict[int, str] = {}
    taken = _header_ids(titled)
    for index in sorted(range(len(titled)), key=lambda index: titled[index].order()):
        found = titled[index]
        if found.header is not None:
            identifiers[index] = found.header.id
            continue
        base = identifier = title_id(found.item.day, found.title, fallback="entry")
        suffix = 2
        while identifier in taken:
            identifier = f"{base}~{suffix}"
            suffix += 1
        taken.add(identifier)
        identifiers[index] = identifier
    return identifiers


def entries(files: Mapping[str, str]) -> list[Entry]:
    """Every entry of the Journal files given by repository path, with its stable id.

    An entry with a header keeps the header's id. One without a header gets the id of its
    day and title; when two such entries would share an id, the later ones get a "~2",
    "~3" suffix, in an order that the compaction does not change: by day, then day file
    and entry files, then path and line. A malformed header counts as none. Two
    headers with the same id are an error. Entries are returned in path and line order.
    """
    titled = _titled(files)
    identifiers = _identifiers(titled)
    return [
        Entry(
            identifiers[index],
            found.item.day,
            found.title,
            found.header,
            found.path,
            found.item.first,
            found.item.end,
            entry_text(found.lines, found.item),
        )
        for index, found in enumerate(titled)
    ]


def citations(text: str) -> list[str]:
    """The entry ids that text cites as journal:<id>, in order, without repetition."""
    return list(dict.fromkeys(match.group(1) for match in _CITATION.finditer(text)))


def entry_path(day: date, title: Title) -> str:
    """Where `trama journal add` writes an entry: the day folder, named HHMM-slug.md."""
    name = title_id(day, title).removeprefix(f"{day.isoformat()}-")
    return f"{JOURNAL.as_posix()}/{day:%Y/%m/%d}/{name}.md"


def render(title: str, header: Header, body: str) -> str:
    """The text of a new entry file: title, header, a blank line and the body."""
    return f"## {title}\n{header.render()}\n\n{body.strip()}\n"


def check_recent(at: datetime, now: datetime, policy: Policy) -> None:
    """A new entry is dated within policy.accept_days before today, and not in the future.

    The window keeps the Journal honest about when things were written: an entry about an
    older day is an entry of today, with fixes pointing to the one it corrects.
    """
    if at > now + _CLOCK_SKEW:
        raise EntryError(f"the entry is in the future: {at.isoformat(timespec='minutes')}")
    oldest = now.astimezone(policy.timezone).date() - timedelta(days=policy.accept_days)
    if at.astimezone(policy.timezone).date() < oldest:
        raise EntryError(
            f"only entries from {oldest} on are accepted; a correction is an entry of today"
            " with fixes pointing at the old one"
        )


def _new_lines(path: str, text: str) -> tuple[JournalFile, list[str]]:
    """The layout and lines of a new entry file that sits in its day folder, as one entry."""
    prefix = f"{JOURNAL.as_posix()}/"
    if not path.startswith(prefix):
        raise EntryError(f"the entry belongs in {prefix}: {path}")
    layout = journal_file(path.removeprefix(prefix), path)
    if layout is None or layout.layout != "entry":
        raise EntryError(f"a new entry is a file in YYYY/MM/DD/: {path}")
    if not text.endswith("\n"):
        raise EntryError("the entry ends with a line break")
    lines = split_lines(text)
    try:
        journal_entries(path, lines, layout, strict=True)
    except JournalError as error:
        raise EntryError("the entry is a single title followed by text") from error
    if fence_left_open(lines):
        # Joined into the day file, the open fence would hide the titles that follow it.
        raise EntryError("the entry leaves a code block open")
    return layout, lines


def _new_title_and_header(lines: list[str]) -> tuple[Title, Header]:
    """The timed title and the header of a new entry, followed by a blank line and text."""
    title = parse_title(lines[0])
    header = parse_header(lines[1]) if len(lines) > 1 else None
    if title is None or title.clock is None:
        raise EntryError("the title is '## Title · HH:MM'")
    if header is None:
        raise EntryError("the '<!-- journal ... -->' header is missing right below the title")
    if len(lines) < _MIN_ENTRY_LINES or lines[2] != "" or not lines[3].strip():
        raise EntryError("after the header come a blank line and the text")
    return title, header


def _check_agreement(path: str, day: date, title: Title, header: Header, policy: Policy) -> None:
    """The id, the file name, the title and the time agree, in the Journal's time zone."""
    stem = PurePosixPath(path).stem
    local = header.at.astimezone(policy.timezone)
    if header.id != f"{day.isoformat()}-{stem}":
        raise EntryError(f"the id {header.id} does not match the file {path}")
    if stem != entry_path(day, title).rsplit("/", 1)[-1].removesuffix(".md"):
        raise EntryError(f"the file name does not match the title: {path}")
    if local.date() != day or local.strftime("%H:%M") != title.clock:
        raise EntryError("the header time, the title and the file name disagree")
    if header.at.utcoffset() != local.utcoffset():
        raise EntryError(f"the header time is outside the time zone {policy.timezone.key}")


def _check_unique(header: Header, existing: Iterable[Entry]) -> None:
    """No entry has the id or the key, and fixes names one that exists."""
    recorded = list(existing)
    for other in recorded:
        if other.id == header.id:
            raise EntryError(f"an entry with the id {header.id} already exists: {other.path}")
        if header.key is not None and other.header and other.header.key == header.key:
            raise EntryError(f"the key {header.key} is already recorded: {other.path}")
    if header.fixes is not None and all(other.id != header.fixes for other in recorded):
        raise EntryError(f"the errata points at an id that does not exist: {header.fixes}")


def check_new(
    path: str, text: str, existing: Iterable[Entry], now: datetime, policy: Policy
) -> Entry:
    """Check one new entry file against the entries already recorded and return it.

    The file must sit in its day folder, be exactly one titled entry with a header and
    text, and carry an id, a time and a key that agree with each other and that no other
    entry has. Its time is within the policy's window, as of now. An errata (fixes) must
    point to an entry that exists.

    Raises:
        EntryError: the file breaks one of those rules; the message says which.
    """
    layout, lines = _new_lines(path, text)
    title, header = _new_title_and_header(lines)
    _check_agreement(path, layout.day, title, header, policy)
    check_recent(header.at, now, policy)
    _check_unique(header, existing)
    return Entry(header.id, layout.day, title, header, path, 0, len(lines), text.rstrip())
