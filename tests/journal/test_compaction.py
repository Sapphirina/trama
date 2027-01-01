"""Closing a day: the entry files it read join the day file, byte for byte."""

import pytest

from trama.journal.compaction import CompactionError, check, close
from trama.journal.entries import entries

J = "memory/journal"
NOON = f"{J}/2026/12/28/1200-lunch.md"
NIGHT = f"{J}/2026/12/28/2200-night.md"
LATE = f"{J}/2026/12/28/2350-late.md"
DAY_28 = f"{J}/2026/12/2026-12-28.md"
DAY_27 = f"{J}/2026/12/2026-12-27.md"
OLD_27 = f"{J}/2026/12/27/0800-coffee.md"


def entry(title: str, text: str) -> str:
    return f"## {title}\n\n{text}\n"


def test_closing_joins_the_entry_files_in_time_order() -> None:
    files = {NIGHT: entry("Night · 22:00", "Moon."), NOON: entry("Lunch · 12:00", "Soup.")}
    assert close(files, [NIGHT, NOON]) == {
        DAY_28: "## Lunch · 12:00\n\nSoup.\n\n## Night · 22:00\n\nMoon.\n"
    }


def test_only_the_files_that_were_read_are_closed() -> None:
    files = {NOON: entry("Lunch · 12:00", "Soup."), LATE: entry("Late · 23:50", "Arrived.")}
    after = close(files, [NOON])
    assert after == {DAY_28: files[NOON], LATE: files[LATE]}


def test_a_late_entry_is_appended_to_an_already_closed_day() -> None:
    old = "## Morning\n\nCoffee."  # A legacy day without the final line break.
    after = close({DAY_28: old, NIGHT: entry("Night · 22:00", "Moon.")}, [NIGHT])
    assert after == {DAY_28: old + "\n\n## Night · 22:00\n\nMoon.\n"}


def test_several_days_close_each_into_its_own_file() -> None:
    files = {OLD_27: entry("Coffee · 08:00", "Bread."), NOON: entry("Lunch · 12:00", "Soup.")}
    assert set(close(files, [OLD_27, NOON])) == {DAY_27, DAY_28}


def test_the_ids_survive_the_close() -> None:
    header = "<!-- journal id=2026-12-28-1200-lunch at=2026-12-28T12:00-05:00 by=s -->"
    files = {NOON: f"## Lunch · 12:00\n{header}\n\nSoup.\n", NIGHT: entry("Night · 22:00", "Moon.")}
    before = {e.id: e.text for e in entries(files)}
    assert {e.id: e.text for e in entries(close(files, [NOON, NIGHT]))} == before


@pytest.mark.parametrize("path", [DAY_28, f"{J}/2026/12/28/nothing.md", "memory/other.md"])
def test_only_entry_files_that_exist_can_be_closed(path: str) -> None:
    files = {DAY_28: entry("Morning", "Coffee.")}
    with pytest.raises(CompactionError, match="not a Journal entry file"):
        close(files, [path])


def test_check_refuses_an_edit_or_a_lost_entry() -> None:
    before = {DAY_28: entry("Morning", "Coffee."), NOON: entry("Lunch · 12:00", "Soup.")}
    with pytest.raises(CompactionError, match="changed the content"):
        check(before, {DAY_28: entry("Morning", "Tea."), NOON: before[NOON]})
    with pytest.raises(CompactionError, match="changed the Journal entries"):
        check(before, {DAY_28: before[DAY_28]})
