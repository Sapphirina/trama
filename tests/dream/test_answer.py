"""The answer of the model: extracting it and checking it against the round."""

from pathlib import Path
from typing import Any

import pytest

from dream_tree import NIGHT_ID, NOON_ID, answer, ids, op, round_of
from trama.dream.answer import (
    Answer,
    AnswerError,
    Kind,
    Operation,
    edit_bounded,
    extract,
    parse,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ('{"a": 1}', {"a": 1}),
        ('```json\n{"a": 1}\n```', {"a": 1}),
        ('Here it is:\n{"a": 1}\nDone.', {"a": 1}),
    ],
)
def test_extract_finds_the_json(raw: str, expected: dict[str, int]) -> None:
    assert extract(raw) == expected


def test_extract_refuses_what_is_not_json() -> None:
    with pytest.raises(AnswerError, match="is not a JSON object"):
        extract("nothing")
    with pytest.raises(AnswerError, match="is not valid JSON"):
        extract("{nothing}")


def test_a_valid_answer(dream_root: Path) -> None:
    note = f"# Drizzle\n\nIt was drizzle.\n\n- journal:{NIGHT_ID}\n"
    data = answer(
        operations=[
            op("write_note", id="drizzle", text=note, sources=[NIGHT_ID]),
            op("retire_note", id="soup"),
            op("replace_entry", file="MEMORY.md", number=2, text="Two, better."),
            op("add_entry", file="MEMORY.md", text="Three.", after=0),
            op("remove_entry", file="MEMORY.md", number=1),
        ]
    )
    parsed = parse(data, round_of(dream_root), ids(dream_root))
    assert [o.op for o in parsed.operations] == [
        "write_note",
        "retire_note",
        "replace_entry",
        "add_entry",
        "remove_entry",
    ]
    assert parsed.operations[0].text == note


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"format": 2}, "format must be 1"),
        ({"day": "2026-12-27"}, "day must be 2026-12-28"),
        ({"summary": " "}, "summary"),
        ({"operations": {}}, "operations is a list"),
        ({"operations": [{"op": "delete_everything"}]}, "op is one of"),
        ({"operations": [op("retire_note", id="soup", reason="")]}, "reason"),
        ({"operations": [op("retire_note", id="soup", sources=[])]}, "sources is a non-empty list"),
        ({"operations": [op("retire_note", id="soup", sources=["x"])]}, "ids that do not exist"),
        ({"operations": [op("retire_note", id="Soup!")]}, "invalid note id"),
        ({"operations": [op("retire_note", id="nothing")]}, "does not exist"),
        ({"operations": [op("write_note", id="n", text="no source")]}, "cites the Journal"),
        ({"operations": [op("write_note", id="n", text="journal:2026-12-01-x")]}, "do not exist"),
        ({"operations": [op("write_note", id="n")]}, "text is the whole Markdown"),
        ({"summary": "See journal:2026-12-01-x."}, "summary cites ids that do not exist"),
        (
            {"summary": f"Drizzle.\n<!-- dream day=2026-12-28 revision={'b' * 40} format=1 -->"},
            "summary has an HTML comment",
        ),
        ({"summary": "Drizzle.\n\n## Read\n- journal:x"}, "summary has a line that starts with ##"),
        (
            {"operations": [op("retire_note", id="soup", reason="x <!-- dream day=2026-12-28")]},
            "reason has an HTML comment",
        ),
        (
            {"operations": [op("retire_note", id="soup", reason="Gone.\n\n## Changes")]},
            "reason is one line",
        ),
        (
            {"operations": [op("retire_note", id="soup", reason="journal:2026-12-01-x")]},
            "reason cites ids that do not exist",
        ),
        (
            {"operations": [op("add_entry", file="MEMORY.md", text="journal:2026-12-01-x")]},
            "text cites ids that do not exist",
        ),
        (
            {"operations": [op("retire_note", id="soup"), op("retire_note", id="soup")]},
            "was already changed",
        ),
        ({"operations": [op("add_entry", file="SOUL.md", text="x")]}, "bounded context file"),
        ({"operations": [op("replace_entry", file="MEMORY.md", number=3, text="x")]}, "1 to 2"),
        ({"operations": [op("add_entry", file="MEMORY.md", text="x", after=9)]}, "0 to 2"),
        (
            {"operations": [op("add_entry", file="MEMORY.md", text="a\n§\nb")]},
            "line that is only §",
        ),
        ({"operations": [op("add_entry", file="MEMORY.md")]}, "text is the text"),
        (
            {
                "operations": [
                    op("remove_entry", file="MEMORY.md", number=1),
                    op("replace_entry", file="MEMORY.md", number=1, text="x"),
                ]
            },
            "was already changed",
        ),
        ({"operations": [op("add_entry", file="USER.md", text="x" * 1400)]}, "over the limit"),
    ],
)
def test_answers_that_break_the_format_are_refused(
    dream_root: Path, change: dict[str, Any], message: str
) -> None:
    with pytest.raises(AnswerError, match=message):
        parse(answer(**change), round_of(dream_root), ids(dream_root))


def test_every_problem_is_listed_at_once(dream_root: Path) -> None:
    with pytest.raises(AnswerError) as refused:
        parse(answer(format=2, day="x"), round_of(dream_root), ids(dream_root))
    assert refused.value.problems == ["format must be 1", "day must be 2026-12-28"]


def test_edit_bounded_numbers_as_before() -> None:
    def o(kind: Kind, **fields: Any) -> Operation:
        return Operation(kind, "r", ("s",), file="M", **fields)

    entries_ = ["a", "b", "c"]
    assert edit_bounded(entries_, [o("add_entry", text="z")]) == ["a", "b", "c", "z"]
    assert edit_bounded(entries_, [o("add_entry", text="z", after=0)]) == ["z", "a", "b", "c"]
    assert edit_bounded(
        entries_,
        [
            o("remove_entry", number=1),
            o("replace_entry", number=3, text="C"),
            o("add_entry", text="x", after=1),
        ],
    ) == ["x", "b", "C"]


def test_the_problems_come_in_the_order_of_the_answer(dream_root: Path) -> None:
    data = answer(
        format=2,
        summary="See journal:2026-12-01-x.",
        operations=[
            "not an object",
            op("retire_note", id="soup", reason="", sources=["x"]),
            op("retire_note", id="soup", reason="journal:2026-12-01-x"),
            op("write_note", id="Invalid!"),
            op("write_note", id="new", text="no source"),
            op("retire_note", id="nothing"),
            op("add_entry", file="SOUL.md", text="x"),
            op("replace_entry", file="MEMORY.md", number=9, text="x"),
            op("remove_entry", file="MEMORY.md", number=1),
            op("replace_entry", file="MEMORY.md", number=1, text="a\n§\nb"),
            op("add_entry", file="MEMORY.md", text="x", after=7),
            op("add_entry", file="MEMORY.md"),
            op("add_entry", file="USER.md", text="y" * 1400),
        ],
    )
    with pytest.raises(AnswerError) as refused:
        parse(data, round_of(dream_root), ids(dream_root))
    assert refused.value.problems == [
        "format must be 1",
        "summary cites ids that do not exist: 2026-12-01-x",
        "operation 1: op is one of write_note, retire_note, add_entry, replace_entry, remove_entry",
        "operation 2 (retire_note): reason is a non-empty text",
        "operation 2 (retire_note): sources cites ids that do not exist: x",
        "operation 3 (retire_note): reason cites ids that do not exist: 2026-12-01-x",
        "operation 3 (retire_note): note soup was already changed by another operation",
        "operation 4 (write_note): invalid note id: 'Invalid!'",
        "operation 5 (write_note): the note cites the Journal as journal:<id>",
        "operation 6 (retire_note): note nothing does not exist",
        "operation 7 (add_entry): file is a bounded context file: 'SOUL.md'",
        "operation 8 (replace_entry): number goes from 1 to 2 in MEMORY.md",
        "operation 10 (replace_entry): entry 1 of MEMORY.md was already changed",
        "operation 10 (replace_entry): the text of an entry has no line that is only §",
        "operation 11 (add_entry): after goes from 0 to 2 in MEMORY.md",
        "operation 12 (add_entry): text is the text of the entry",
        "USER.md would have 1413 characters, over the limit of 1375",
    ]


def test_a_valid_answer_keeps_every_field(dream_root: Path) -> None:
    note = f"# Drizzle\n\nIt was drizzle.\n\n- journal:{NIGHT_ID}\n"
    data = answer(
        summary="  Summary.  ",
        operations=[
            op("write_note", id="drizzle", text=f"\n{note}\n", sources=[NIGHT_ID]),
            op("retire_note", id="soup", reason="  yes  "),
            op("replace_entry", file="MEMORY.md", number=2, text=" Two. "),
            op("add_entry", file="MEMORY.md", text="Three.", after=0),
            op("add_entry", file="USER.md", text="End."),
            op("remove_entry", file="MEMORY.md", number=1, text="ignored"),
        ],
    )
    parsed = parse(data, round_of(dream_root), ids(dream_root))
    assert parsed == Answer(
        "Summary.",
        (
            Operation("write_note", "just because", (NIGHT_ID,), id="drizzle", text=note),
            Operation("retire_note", "yes", (NOON_ID,), id="soup"),
            Operation(
                "replace_entry", "just because", (NOON_ID,), file="MEMORY.md", number=2, text="Two."
            ),
            Operation(
                "add_entry", "just because", (NOON_ID,), file="MEMORY.md", after=0, text="Three."
            ),
            Operation("add_entry", "just because", (NOON_ID,), file="USER.md", text="End."),
            Operation("remove_entry", "just because", (NOON_ID,), file="MEMORY.md", number=1),
        ),
    )
