"""Applying an answer: notes, bounded files, closing the day and the report."""

from pathlib import Path

import pytest

from dream_tree import (
    DAY_28,
    MORNING_ID,
    NIGHT,
    NIGHT_ID,
    NOON,
    NOON_ID,
    J,
    answer,
    ids,
    op,
    round_of,
)
from trama.dream.answer import parse
from trama.dream.apply import apply, render_report
from trama.dream.context import DreamError, Round
from trama.journal.add import read_journal
from trama.journal.entries import entries


def test_apply_writes_everything_and_closes_the_day(dream_root: Path) -> None:
    round = round_of(dream_root)
    note = f"# Drizzle\n\nIt was drizzle.\n\n- journal:{NIGHT_ID}\n"
    parsed = parse(
        answer(
            operations=[
                op("write_note", id="drizzle", text=note, sources=[NIGHT_ID]),
                op("retire_note", id="soup"),
                op("replace_entry", file="MEMORY.md", number=2, text="Two, better."),
            ]
        ),
        round,
        ids(dream_root),
    )
    applied = apply(dream_root, round, parsed)
    assert applied.closed == (NOON_ID, NIGHT_ID)
    assert set(applied.removed) == {NOON, NIGHT, "memory/knowledge/soup.md"}
    assert not (dream_root / J / "28").exists()
    assert (dream_root / "memory/knowledge/drizzle.md").read_text() == note
    assert (dream_root / "MEMORY.md").read_text() == "One.\n§\nTwo, better.\n"
    day = (dream_root / DAY_28).read_text()
    assert day.startswith("## Morning\n\nCoffee.\n\n## Lunch · 12:00\n")
    assert {e.id for e in entries(read_journal(dream_root))} == ids_before(round)
    report = (dream_root / applied.report).read_text()
    assert report == render_report(round, parsed)
    assert report.startswith(f"<!-- dream day=2026-12-28 revision={round.data['revision']}")
    assert f"- journal:{NOON_ID}" in report
    assert "- replace_entry MEMORY.md [2]: just because (journal:2026-12-28-1200-lunch)" in report


def ids_before(round: Round) -> set[str]:
    return {"2026-12-20-rain", MORNING_ID, NOON_ID, NIGHT_ID, "2026-12-29-0900-today"}


def test_a_day_dreamed_again_keeps_its_report(dream_root: Path) -> None:
    first = round_of(dream_root)
    apply(dream_root, first, parse(answer(), first, ids(dream_root)))
    again = round_of(dream_root, again=True)
    applied = apply(dream_root, again, parse(answer(summary="Once more."), again, ids(dream_root)))
    report = (dream_root / applied.report).read_text()
    assert report.count("<!-- dream day=2026-12-28") == len([first, again])
    assert report.endswith("- none\n") and "Once more." in report
    assert applied.closed == ()


def test_apply_refuses_a_tree_that_changed_since_prepare(dream_root: Path) -> None:
    round = round_of(dream_root)
    (dream_root / "MEMORY.md").write_text("Other.\n")
    with pytest.raises(DreamError, match=r"MEMORY\.md changed"):
        apply(dream_root, round, parse(answer(), round, ids(dream_root)))
    (dream_root / "MEMORY.md").write_text("One.\n§\nTwo.\n")
    (dream_root / NOON).unlink()
    with pytest.raises(DreamError, match="changed since prepare"):
        apply(dream_root, round, parse(answer(), round, ids(dream_root)))


def test_apply_refuses_an_entry_or_a_note_edited_since_prepare(dream_root: Path) -> None:
    round = round_of(dream_root)
    night = (dream_root / NIGHT).read_text()
    (dream_root / NIGHT).write_text(night.replace("\n\n", "\n\nSomething else. ", 1))
    with pytest.raises(DreamError, match=f"entry {NIGHT_ID} changed since prepare"):
        apply(dream_root, round, parse(answer(), round, ids(dream_root)))
    (dream_root / NIGHT).write_text(night)
    note = dream_root / "memory/knowledge/soup.md"
    note.write_text(note.read_text() + "Edited.\n")
    with pytest.raises(DreamError, match="the KnowledgeDB changed since prepare"):
        apply(dream_root, round, parse(answer(), round, ids(dream_root)))
    assert (dream_root / NIGHT).exists() and "Edited." in note.read_text()
