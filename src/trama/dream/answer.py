"""The answer of the model to one round: operations, checked before anything is written.

The model proposes; the engine decides. An answer that breaks any rule of the format is
refused as a whole, with every problem listed, so that a retry can fix them all at once.
"""

import json
import re
from dataclasses import dataclass, field, replace
from typing import Any, Literal

from trama.config import FORMAT
from trama.dream.context import Round
from trama.journal.entries import citations
from trama.knowledge import NOTE_ID
from trama.memory.status import SEPARATOR, bounded_text

type Kind = Literal["write_note", "retire_note", "add_entry", "replace_entry", "remove_entry"]
_KINDS: tuple[Kind, ...] = (
    "write_note",
    "retire_note",
    "add_entry",
    "replace_entry",
    "remove_entry",
)
_FENCE = re.compile(r"^```(?:json)?\s*\n(?P<body>.*)\n```\s*$", re.DOTALL)


class AnswerError(ValueError):
    """An answer the engine refuses, with every problem it found."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("the model's answer was refused:\n- " + "\n- ".join(problems))
        self.problems = problems


@dataclass(frozen=True, slots=True)
class Operation:
    """One change the model proposes, with why and from which entries."""

    op: Kind
    reason: str
    sources: tuple[str, ...]
    id: str | None = None
    file: str | None = None
    number: int | None = None
    after: int | None = None
    text: str | None = None


@dataclass(frozen=True, slots=True)
class Answer:
    """An answer that passed every rule: the round's summary and its operations, in order."""

    summary: str
    operations: tuple[Operation, ...]


def edit_bounded(entries: list[str], operations: list[Operation]) -> list[str]:
    """The entries of a bounded file after the operations, numbered as before them."""
    replaced = {op.number: op.text for op in operations if op.op == "replace_entry"}
    removed = {op.number for op in operations if op.op == "remove_entry"}
    inserted: dict[int, list[str]] = {}
    for op in operations:
        if op.op == "add_entry" and op.text is not None:
            position = len(entries) if op.after is None else op.after
            inserted.setdefault(position, []).append(op.text)
    result = list(inserted.get(0, []))
    for number, entry in enumerate(entries, 1):
        if number not in removed:
            result.append(replaced.get(number) or entry)
        result += inserted.get(number, [])
    return result


def extract(raw: str) -> Any:
    """The JSON object in raw, which may come inside a Markdown fence or with prose around."""
    text = raw.strip()
    fenced = _FENCE.match(text)
    if fenced:
        text = fenced.group("body")
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start == -1 or end <= start:
            raise AnswerError(["the answer is not a JSON object"]) from None
        try:
            return json.loads(text[start : end + 1])
        except json.JSONDecodeError as error:
            raise AnswerError([f"the answer is not valid JSON: {error}"]) from None


def _int(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _report_marks(field: str, text: str) -> list[str]:
    """What in a summary or a reason would pass for the report's own structure.

    The engine writes the report's header as an HTML comment and its sections as ## headings,
    and the gate counts the headers, so the model's text carries neither.
    """
    problems = []
    if "<!--" in text:
        problems.append(f"{field} has an HTML comment (<!--), which only the engine writes")
    if any(line.lstrip().startswith("##") for line in text.splitlines()):
        problems.append(f"{field} has a line that starts with ##, which only the engine writes")
    return problems


def _missing(text: str, journal_ids: set[str]) -> list[str]:
    """The ids that text cites as journal:<id> and that the Journal does not have."""
    return [cited for cited in citations(text) if cited not in journal_ids]


@dataclass(frozen=True, slots=True)
class _Check:
    """One parse: the round it answers, the Journal's ids, and what it has found so far."""

    round: Round
    journal_ids: set[str]
    problems: list[str] = field(default_factory=list)
    touched_notes: set[str] = field(default_factory=set)
    touched_entries: set[tuple[str, int]] = field(default_factory=set)

    def missing(self, text: str) -> list[str]:
        return _missing(text, self.journal_ids)

    def summary(self, data: dict[str, Any]) -> str:
        if data.get("format") != FORMAT:
            self.problems.append(f"format must be {FORMAT}")
        if data.get("day") != self.round.data["day"]:
            self.problems.append(f"day must be {self.round.data['day']}")
        summary = data.get("summary")
        if not isinstance(summary, str) or not summary.strip():
            self.problems.append("summary is a non-empty text")
            return ""
        if missing := self.missing(summary):
            self.problems.append(f"summary cites ids that do not exist: {', '.join(missing)}")
        self.problems.extend(_report_marks("summary", summary))
        return summary

    def operation(self, position: int, item: Any) -> Operation | None:
        where = f"operation {position}"
        if not isinstance(item, dict) or item.get("op") not in _KINDS:
            self.problems.append(f"{where}: op is one of {', '.join(_KINDS)}")
            return None
        kind: Kind = item["op"]
        where = f"{where} ({kind})"
        base = self.base(where, kind, item)
        if kind in ("write_note", "retire_note"):
            return self.note(where, base, item)
        return self.bounded_entry(where, base, item)

    def base(self, where: str, kind: Kind, item: dict[str, Any]) -> Operation:
        """The fields every operation has: reason and sources."""
        reason = item.get("reason")
        if not isinstance(reason, str) or not reason.strip():
            self.problems.append(f"{where}: reason is a non-empty text")
        sources = item.get("sources")
        if (
            not isinstance(sources, list)
            or not sources
            or not all(isinstance(source, str) for source in sources)
        ):
            self.problems.append(f"{where}: sources is a non-empty list of entry ids")
            sources = []
        unknown = [source for source in sources if source not in self.journal_ids]
        if unknown:
            self.problems.append(
                f"{where}: sources cites ids that do not exist: {', '.join(unknown)}"
            )
        if isinstance(reason, str) and (missing := self.missing(reason)):
            self.problems.append(
                f"{where}: reason cites ids that do not exist: {', '.join(missing)}"
            )
        if isinstance(reason, str):
            if "\n" in reason.strip() or "\r" in reason.strip():
                self.problems.append(f"{where}: reason is one line, an item of the report")
            self.problems.extend(
                f"{where}: {problem}" for problem in _report_marks("reason", reason)
            )
        return Operation(kind, str(reason or "").strip(), tuple(sources))

    def note(self, where: str, base: Operation, item: dict[str, Any]) -> Operation | None:
        """write_note or retire_note."""
        note = item.get("id")
        if not isinstance(note, str) or NOTE_ID.fullmatch(note) is None:
            self.problems.append(f"{where}: invalid note id: {note!r}")
            return None
        if note in self.touched_notes:
            self.problems.append(f"{where}: note {note} was already changed by another operation")
        self.touched_notes.add(note)
        if base.op == "retire_note":
            if note not in {item["id"] for item in self.round.data["notes"]}:
                self.problems.append(f"{where}: note {note} does not exist")
            return replace(base, id=note)
        text = item.get("text")
        if not isinstance(text, str) or not text.strip():
            self.problems.append(f"{where}: text is the whole Markdown of the note")
            return None
        if not citations(text):
            self.problems.append(f"{where}: the note cites the Journal as journal:<id>")
        if missing := self.missing(text):
            self.problems.append(
                f"{where}: the note cites ids that do not exist: {', '.join(missing)}"
            )
        return replace(base, id=note, text=text.strip() + "\n")

    def bounded_entry(self, where: str, base: Operation, item: dict[str, Any]) -> Operation | None:
        """add_entry, replace_entry or remove_entry, on a bounded file."""
        file = item.get("file")
        bounded = {row["path"]: row["entries"] for row in self.round.bounded}
        if file not in bounded:
            self.problems.append(f"{where}: file is a bounded context file: {file!r}")
            return None
        size = len(bounded[file])
        if base.op == "add_entry":
            after = _int(item.get("after"))
            if item.get("after") is not None and (after is None or not 0 <= after <= size):
                self.problems.append(f"{where}: after goes from 0 to {size} in {file}")
                return None
            placed = replace(base, file=file, after=after)
        else:
            number = _int(item.get("number"))
            if number is None or not 1 <= number <= size:
                self.problems.append(f"{where}: number goes from 1 to {size} in {file}")
                return None
            if (file, number) in self.touched_entries:
                self.problems.append(f"{where}: entry {number} of {file} was already changed")
            self.touched_entries.add((file, number))
            placed = replace(base, file=file, number=number)
        if base.op == "remove_entry":
            return placed
        text = self.entry_text(where, item.get("text"))
        return None if text is None else replace(placed, text=text)

    def entry_text(self, where: str, text: Any) -> str | None:
        """The text of an entry of a bounded file, stripped, or None when it is refused."""
        if not isinstance(text, str) or not text.strip():
            self.problems.append(f"{where}: text is the text of the entry")
            return None
        if any(line.strip() == SEPARATOR for line in text.splitlines()):
            self.problems.append(f"{where}: the text of an entry has no line that is only §")
            return None
        if missing := self.missing(text):
            self.problems.append(f"{where}: text cites ids that do not exist: {', '.join(missing)}")
        return text.strip()

    def limits(self, operations: list[Operation]) -> None:
        """Every bounded file within its limit after the operations."""
        for row in self.round.bounded:
            file, limit = row["path"], row["limit"]
            mine = [op for op in operations if op.file == file]
            size = len(bounded_text(edit_bounded(row["entries"], mine))) if mine else 0
            if size > limit:
                self.problems.append(
                    f"{file} would have {size} characters, over the limit of {limit}"
                )


def parse(data: Any, round: Round, journal_ids: set[str]) -> Answer:
    """The answer in data, checked against the round it answers and the Journal's ids.

    Raises:
        AnswerError: with every problem found, in the order of the answer; an answer that
            breaks one rule is refused whole.
    """
    if not isinstance(data, dict):
        raise AnswerError(["the answer is a JSON object"])
    check = _Check(round, journal_ids)
    summary = check.summary(data)
    items = data.get("operations")
    if not isinstance(items, list):
        raise AnswerError([*check.problems, "operations is a list"])
    found = [check.operation(position, item) for position, item in enumerate(items, 1)]
    operations = [operation for operation in found if operation is not None]
    check.limits(operations)
    if check.problems:
        raise AnswerError(check.problems)
    return Answer(summary.strip(), tuple(operations))
