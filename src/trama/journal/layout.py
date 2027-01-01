"""The format of the Journal: where its files sit and how they split into entries.

The Journal has two layouts. Each new entry is its own file, YYYY/MM/DD/HHMM-slug.md, so
concurrent writers never touch the same file. When the day is over, the compaction joins
its entries, byte for byte, into one file per day, YYYY/MM/YYYY-MM-DD.md, with one entry
per "## " heading. Both are read the same way and keep their day. See README.md.
"""

import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Literal

type Layout = Literal["entry", "day"]

JOURNAL = Path("memory/journal")


class JournalError(ValueError):
    """A Journal file or entry out of the format; the base of the journal package's errors."""


_DATE_STEM = re.compile(r"\d{4}-\d{2}-\d{2}")
# One entry file: an optional local time of annotation (HHMM-), then a lowercase ASCII
# slug. Four digits and a hyphen are always read as the time, so 2500-late is invalid.
ENTRY_NAME = re.compile(r"(?:(?:[01]\d|2[0-3])[0-5]\d-|(?!\d{4}-))[a-z0-9]+(?:-[a-z0-9]+)*")
_DAY_DIRECTORY = re.compile(r"\d{4}/\d{2}/\d{2}")
_FENCE = re.compile(r" {0,3}(`{3,}|~{3,})(.*)")


def _scan(lines: list[str]) -> tuple[list[tuple[int, str]], bool]:
    """The index and text of every heading outside code fences, and if a fence is left open."""
    fence = ""
    headings = []
    for index, line in enumerate(lines):
        if match := _FENCE.fullmatch(line):
            marker, suffix = match.groups()
            if not fence:
                fence = marker
            elif marker.startswith(fence) and not suffix.strip():
                fence = ""
        elif not fence and line.startswith("#"):
            headings.append((index, line))
    return headings, bool(fence)


def _headings(lines: list[str]) -> list[tuple[int, str]]:
    return _scan(lines)[0]


def fence_left_open(lines: list[str]) -> bool:
    """Whether the lines end inside a code fence, which would swallow whatever follows them."""
    return _scan(lines)[1]


def _entry_starts(lines: list[str]) -> list[int]:
    return [
        index for index, line in _headings(lines) if line.startswith("## ") and line[3:].strip()
    ]


def split_lines(text: str) -> list[str]:
    """Lines of a source file, without the empty string after its final line break."""
    lines = text.split("\n")
    if lines[-1] == "":
        lines.pop()
    return lines


@dataclass(frozen=True, slots=True)
class JournalFile:
    """Where a Journal file sits: one entry or one day, and its date."""

    layout: Layout
    day: date


def journal_file(relative: str, shown: str = "") -> JournalFile | None:
    """Return the layout and date of a Journal file, from its path inside the collection.

    An entry file lives at YYYY/MM/DD/<name>.md and a daily file at YYYY/MM/YYYY-MM-DD.md.
    Other files, including any that is not Markdown, are skipped (None); a file that claims
    a layout with a wrong date is an error, named as shown, or as relative when shown is
    empty.
    """
    path = Path(relative)
    shown = shown or relative
    if path.suffix != ".md":
        return None
    parent = path.parent.as_posix()
    if _DAY_DIRECTORY.fullmatch(parent):
        if ENTRY_NAME.fullmatch(path.stem) is None:
            raise JournalError(f"invalid entry name in the Journal: {shown}")
        try:
            return JournalFile("entry", date.fromisoformat(parent.replace("/", "-")))
        except ValueError:
            raise JournalError(f"invalid date in the entry folder: {shown}") from None
    if not _DATE_STEM.fullmatch(path.stem):
        return None
    if path.parts != (path.stem[:4], path.stem[5:7], path.name):
        raise JournalError(f"the day file path does not match its date: {shown}")
    return JournalFile("day", date.fromisoformat(path.stem))


@dataclass(frozen=True, slots=True)
class JournalEntry:
    """One entry of a Journal file: zero-based first line, exclusive end, key and day."""

    first: int
    end: int
    key: str
    day: date


def journal_entries(
    relative: str, lines: list[str], found: JournalFile, *, strict: bool = False
) -> list[JournalEntry]:
    """Split the lines of a Journal file into its entries, for its layout.

    With strict, a file that is empty, untitled or out of its layout's format is an error.
    """
    stem = Path(relative).stem
    if not lines and not strict:
        return []
    starts = _entry_starts(lines)
    if found.layout == "entry":
        if strict and (starts != [0] or not any(line.strip() for line in lines[1:])):
            raise JournalError(f"entry out of format: {relative}")
        return [JournalEntry(0, len(lines), f"{found.day}/{stem}", found.day)]
    if not starts and strict:
        raise JournalError(f"day file without entries: {relative}")
    ends = [*starts[1:], len(lines)][: len(starts)]
    return [
        JournalEntry(first, end, f"{found.day}:{first + 1}", found.day)
        for first, end in zip(starts, ends, strict=True)
    ]


def entry_text(lines: list[str], entry: JournalEntry) -> str:
    """The text of entry, from its title to its last line, without trailing blank lines."""
    return "\n".join(lines[entry.first : entry.end]).rstrip()
