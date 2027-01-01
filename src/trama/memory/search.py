"""Rank records with SQLite FTS5 and return bounded excerpts, each with its exact lines."""

import re
import sqlite3
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from itertools import islice
from pathlib import Path

from trama.memory.records import Level, RecallError, Record, load_records
from trama.memory.sqlite import TOKENIZER, connect

MAX_QUERY_LENGTH = 1500
_MAX_CANDIDATES = 64
MAX_RESULTS = 4
MAX_RESULT_CHARS = 3500
_WORD = re.compile(r"[^\W_]+")
# Below this many characters, a cropped line says too little to be worth citing.
_MIN_CROP = 80


@dataclass(frozen=True, slots=True)
class Evidence:
    """A Markdown excerpt with an inclusive, one-based line range."""

    id: str
    level: Level
    path: str
    first: int
    last: int
    text: str


def _rank(text: str, records: dict[str, Record]) -> list[str]:
    key = text.strip().casefold()
    if key in records:
        return [key]

    match = match_expression(text)
    if not records or not match:
        return []
    with connect(":memory:") as index:
        try:
            index.execute(
                "CREATE VIRTUAL TABLE search "
                f"USING fts5(id UNINDEXED, body, tokenize='{TOKENIZER}')"
            )
        except sqlite3.OperationalError as error:
            if "no such module: fts5" not in str(error):
                raise
            raise RecallError("this Python's SQLite has no FTS5") from error

        index.executemany(
            "INSERT INTO search VALUES (?, ?)",
            ((record.id, record.text) for record in records.values()),
        )
        ranked = index.execute(
            "SELECT id FROM search WHERE search MATCH ? ORDER BY rank, id LIMIT ?",
            (match, _MAX_CANDIDATES),
        )
        return [key for (key,) in ranked]


def query_terms(text: str) -> list[str]:
    """The words of a query, as the ranking sees them."""
    return _WORD.findall(text)


def match_expression(text: str) -> str:
    """Build an FTS5 query that matches any word of the text."""
    return " OR ".join(f'"{word}"' for word in _WORD.findall(text))


def _tokens(text: str) -> set[str]:
    """Words as FTS5 unicode61 with remove_diacritics sees them: casefolded, unaccented."""
    plain = unicodedata.normalize("NFKD", text.casefold())
    return set(_WORD.findall("".join(c for c in plain if not unicodedata.combining(c))))


def _anchor(lines: list[str], terms: Iterable[str]) -> int:
    """The line whose query terms are rarest within the record; 0 when nothing matches.

    Weighting by rarity keeps words such as "a" or "the" from choosing the passage.
    """
    wanted = _tokens(" ".join(terms))
    found = [_tokens(line) & wanted for line in lines]
    lines_with = {term: sum(term in words for words in found) for term in wanted}
    scores = [sum(1 / lines_with[term] for term in words) for words in found]
    best = max(scores, default=0)
    return scores.index(best) if best else 0


def _crop(line: str, terms: Iterable[str], room: int) -> str:
    """A window of an overlong line centered on the first query term it contains."""
    wanted = _tokens(" ".join(terms))
    plain = unicodedata.normalize("NFKD", line.casefold())
    # Without the combining marks, accented text keeps the original positions.
    folded = "".join(c for c in plain if not unicodedata.combining(c))
    hits = [m.start() for m in _WORD.finditer(folded) if m.group() in wanted]
    center = hits[0] if hits else 0
    width = max(room - 2, 1)
    start = max(0, min(center - width // 2, len(line) - width))
    piece = line[start : start + width]
    return ("…" if start else "") + piece + ("…" if start + width < len(line) else "")


def _window(lines: list[str], anchor: int, room: int) -> tuple[int, int]:
    """The contiguous [start, end) span around anchor that fits room, preferring the heading."""

    def size(a: int, b: int) -> int:
        return sum(len(line) + 1 for line in lines[a:b]) - 1

    start = 0 if size(0, anchor + 1) <= room else anchor
    end = start + 1
    while end < len(lines) and size(start, end + 1) <= room:
        end += 1
    while start > 0 and size(start - 1, end) <= room:
        start -= 1
    return start, end


def _excerpt(record: Record, terms: Iterable[str], room: int) -> tuple[int, int, str] | None:
    lines = record.text.split("\n")
    anchor = _anchor(lines, terms)
    if len(lines[anchor]) > room:
        if room < _MIN_CROP:
            return None
        cropped = _crop(lines[anchor], terms, room)
        return anchor, anchor, cropped
    start, end = _window(lines, anchor, room)
    while end - 1 > anchor and not lines[end - 1].strip():
        end -= 1
    while start < anchor and not lines[start].strip():
        start += 1
    if not "".join(lines[start:end]).strip():
        return None
    return start, end - 1, "\n".join(lines[start:end])


def search(
    text: str,
    records: dict[str, Record],
    *,
    limit: int = MAX_RESULTS,
    budget: int = MAX_RESULT_CHARS,
) -> list[Evidence]:
    """The excerpts of the records that best answer text, ranked in memory.

    Args:
        text: the question, in words.
        records: the records to search, by id.
        limit: the most excerpts to return.
        budget: the most characters of all the excerpts together.

    Returns:
        The excerpts, best first, each with its lines; empty when nothing matches.
    """
    return render_evidence(
        (records[key] for key in _rank(text, records)),
        limit=limit,
        budget=budget,
        terms=query_terms(text),
    )


def render_evidence(
    records: Iterable[Record], *, limit: int, budget: int, terms: Iterable[str] = ()
) -> list[Evidence]:
    """Turn ranked records into excerpts within a result count and character budget.

    Each record gets an equal share of what remains, so a long first hit cannot starve
    the next ones, and a short hit leaves its unused share to the others. The excerpt is
    the contiguous passage around the rarest query terms, so the cited lines stay exact.
    """
    terms = list(terms)
    ranked = list(islice(records, limit))
    remaining = budget
    hits = []
    for position, record in enumerate(ranked):
        key = record.id
        header = f"{key} · {record.level} · {record.path}:{record.first}-{record.last}"
        share = remaining // (len(ranked) - position)
        excerpt = _excerpt(record, terms, share - len(header) - 3)
        if excerpt is None:
            continue
        start, end, text = excerpt
        hits.append(
            Evidence(key, record.level, record.path, record.first + start, record.first + end, text)
        )
        remaining -= len(header) + len(text) + 3
    return hits


def query_journal_days(
    text: str, root: Path, journal_dates: tuple[date, ...], *, level: Level | None = None
) -> list[Evidence]:
    """Search the Journal entries annotated on the given dates, from the Markdown files.

    The persistent index has no annotation dates, so these queries read the sources under
    root. The evidence budget is divided among the dates.
    """
    if not text.strip() or len(text) > MAX_QUERY_LENGTH:
        raise RecallError(f"a query has 1 to {MAX_QUERY_LENGTH} characters")
    dates = tuple(dict.fromkeys(journal_dates))
    if not dates or level == "L2":
        raise RecallError("a search by date is only in the Journal (L3)")
    if len(dates) > MAX_RESULTS:
        raise RecallError(f"a search takes at most {MAX_RESULTS} dates")
    journal = {key: record for key, record in load_records(root).items() if record.level == "L3"}
    return [
        hit
        for day in dates
        for hit in search(
            text,
            {key: record for key, record in journal.items() if record.day == day},
            limit=MAX_RESULTS // len(dates),
            budget=MAX_RESULT_CHARS // len(dates),
        )
    ]
