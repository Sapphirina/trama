"""What is pending and the context of one round."""

import json
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from dream_tree import MORNING_ID, NIGHT_ID, NOON_ID, OLD_ID, J, git, round_of
from trama.config import load
from trama.dream.context import DreamError, pending, prepare, read_round
from trama.journal.add import read_journal
from trama.journal.entries import entries


def test_pending_is_the_days_before_today_with_entry_files(dream_root: Path) -> None:
    found = entries(read_journal(dream_root))
    assert pending(found, date(2026, 12, 29)) == [date(2026, 12, 28)]
    assert pending(found, date(2026, 12, 30)) == [date(2026, 12, 28), date(2026, 12, 29)]
    assert pending(found, date(2026, 12, 28)) == []


def test_prepare_gathers_the_round(dream_root: Path) -> None:
    data = round_of(dream_root).data
    assert data["revision"] == git(dream_root, "rev-parse", "HEAD")
    assert [(e["id"], e["closes"]) for e in data["entries"]] == [
        (NOON_ID, True),
        (NIGHT_ID, True),
    ]
    assert [e["id"] for e in data["dreamed"]] == [MORNING_ID]
    assert [e["id"] for e in data["corrected"]] == [OLD_ID]
    assert data["context"][2] == {"path": "MEMORY.md", "limit": 2200, "entries": ["One.", "Two."]}
    assert data["context"][0] == {"path": "AGENTS.md", "limit": None, "text": "# Agents\n"}
    assert [note["id"] for note in data["notes"]] == ["soup"]
    assert data["prompt"] is None


def test_prepare_again_learns_from_every_entry_of_the_day(dream_root: Path) -> None:
    data = round_of(dream_root, again=True).data
    assert [(e["id"], e["closes"]) for e in data["entries"]] == [
        (MORNING_ID, False),
        (NOON_ID, True),
        (NIGHT_ID, True),
    ]
    assert data["dreamed"] == []


def test_prepare_refuses_a_day_without_entry_files(dream_root: Path) -> None:
    with pytest.raises(DreamError, match="has no entries to dream"):
        prepare(dream_root, load(dream_root), date(2026, 12, 20))
    with pytest.raises(DreamError, match="has no entries"):
        prepare(dream_root, load(dream_root), date(2026, 12, 1), again=True)


def test_read_round_accepts_what_prepare_prints(dream_root: Path) -> None:
    prepared = round_of(dream_root)
    assert read_round(json.loads(json.dumps(prepared.data))) == prepared


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"format": 2}, "format must be 1"),
        ({"day": "yesterday"}, "day is not a date"),
        ({"revision": None}, "day and revision are texts"),
        ({"entries": [{"id": "x"}]}, "entries is a list"),
        ({"entries": [{"id": "x", "path": "p", "text": "t"}]}, "closes"),
        ({"notes": None}, "notes is a list"),
        ({"context": [{"path": "MEMORY.md", "limit": 10}]}, "context is the list"),
        ({"context": [{"path": "AGENTS.md", "text": "x"}]}, "context is the list"),
        ({"context": [{"path": "../../etc/x", "limit": 10, "entries": []}]}, "of the format"),
        ({"prompt": 3}, "prompt is a text"),
    ],
)
def test_read_round_refuses_another_shape(
    dream_root: Path, change: dict[str, Any], message: str
) -> None:
    data = json.loads(json.dumps(round_of(dream_root).data)) | change
    with pytest.raises(DreamError, match=message):
        read_round(data)


@pytest.mark.parametrize(
    "rows",
    [
        lambda rows: rows[:-1],
        lambda rows: [*rows, rows[-1]],
        lambda rows: [*rows[:-1], rows[-1] | {"limit": 99_999}],
        lambda rows: [rows[0] | {"path": "../AGENTS.md"}, *rows[1:]],
    ],
    ids=["one-missing", "repeated", "other-limit", "other-path"],
)
def test_read_round_refuses_a_context_prepare_did_not_print(
    dream_root: Path, rows: Callable[[list[Any]], list[Any]]
) -> None:
    data = json.loads(json.dumps(round_of(dream_root).data))
    data["context"] = rows(data["context"])
    with pytest.raises(DreamError, match="of the format"):
        read_round(data)


def test_the_descriptions_of_a_collection_are_not_read(dream_root: Path) -> None:
    for name in ("memory/knowledge/TEMPLATE.md", f"{J}/28/TEMPLATE.md", "memory/journal/README.md"):
        (dream_root / name).write_text("## Template · 09:00\n\nHow to write.\n", encoding="utf-8")
    data = round_of(dream_root).data
    assert [note["id"] for note in data["notes"]] == ["soup"]
    assert [e["id"] for e in data["entries"]] == [NOON_ID, NIGHT_ID]
