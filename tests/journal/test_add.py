"""Writing an entry with `trama journal add`, and the `trama` command line."""

import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from click.testing import CliRunner

from trama.cli import main
from trama.config import Policy
from trama.journal.add import NewEntry, add, local_minute, read_journal
from trama.journal.entries import EntryError, check_new, entries

# click's exit code for a wrong call.
USAGE_ERROR = 2


POLICY = Policy(ZoneInfo("America/New_York"))
AT = datetime(2026, 12, 29, 9, 20, tzinfo=POLICY.timezone)
PATH = "memory/journal/2026/12/29/0920-the-bench-lamp.md"


def new(title: str = "The bench lamp", body: str = "I moved the lamp.\n") -> NewEntry:
    return NewEntry(title, body, AT, "session/claude-code")


def test_add_writes_an_entry_that_the_check_accepts(root: Path) -> None:
    entry = add(root, new(), AT, POLICY)
    text = (root / PATH).read_text(encoding="utf-8")
    assert entry.path == PATH
    assert text.startswith("## The bench lamp · 09:20\n<!-- journal id=")
    assert check_new(PATH, text, [], AT, POLICY).id == entry.id == "2026-12-29-0920-the-bench-lamp"


@pytest.mark.parametrize(
    ("entry", "message"),
    [
        (new(body="  \n"), "needs text"),
        (new(title="🌙"), "letters or digits"),
        (new(body="One.\n\n## Another title\n\nTwo.\n"), "single title"),
    ],
)
def test_add_refuses_an_invalid_entry(root: Path, entry: NewEntry, message: str) -> None:
    with pytest.raises(EntryError, match=message):
        add(root, entry, AT, POLICY)
    assert read_journal(root) == {}


def test_add_refuses_a_second_entry_with_the_same_title_and_minute(root: Path) -> None:
    add(root, new(), AT, POLICY)
    with pytest.raises(EntryError, match="already exists"):
        add(root, new(body="Other text.\n"), AT, POLICY)


def test_add_refuses_a_key_already_in_a_compacted_day(root: Path) -> None:
    day = root / "memory/journal/2026/12/2026-12-28.md"
    day.parent.mkdir(parents=True)
    keyed = NewEntry("Nightly Check", "Text.\n", AT.replace(day=28), "routine/nightly-check", "k@1")
    add(root, keyed, AT, POLICY)
    moved = root / "memory/journal/2026/12/28/0920-nightly-check.md"
    day.write_text(moved.read_text(encoding="utf-8"), encoding="utf-8")
    moved.unlink()
    with pytest.raises(EntryError, match="the key k@1 is already recorded"):
        add(root, NewEntry("Another", "Text.\n", AT, "routine/nightly-check", "k@1"), AT, POLICY)


def test_a_naive_time_is_local_and_seconds_are_dropped() -> None:
    assert local_minute(datetime(2026, 12, 29, 9, 20, 59), POLICY.timezone) == AT
    utc = datetime.fromisoformat("2026-12-29T14:20:30+00:00")
    assert local_minute(utc, POLICY.timezone) == AT


def test_cli_add_show_and_errors(root: Path) -> None:
    runner = CliRunner()
    root_args = ["--root", str(root)]
    added = runner.invoke(
        main,
        [*root_args, "journal", "add", "The bench lamp", "--at", AT.isoformat()],
        input="I moved the lamp.\n",
        obj=AT,
    )
    assert added.exit_code == 0, added.output
    assert json.loads(added.stdout) == {
        "id": "2026-12-29-0920-the-bench-lamp",
        "path": PATH,
    }
    shown = runner.invoke(
        main, [*root_args, "journal", "show", "2026-12-29-0920-the-bench-lamp"], obj=AT
    )
    assert shown.exit_code == 0
    assert shown.stdout.endswith("\n\nI moved the lamp.\n")
    missing = runner.invoke(main, [*root_args, "journal", "show", "nothing"], obj=AT)
    assert missing.exit_code == 1
    assert "no entry with the id nothing" in missing.stderr
    wrong_time = runner.invoke(
        main, [*root_args, "journal", "add", "Another", "--at", "yesterday"], input="x", obj=AT
    )
    assert wrong_time.exit_code == USAGE_ERROR
    assert "YYYY-MM-DDTHH:MM" in wrong_time.stderr
    assert [e.id for e in entries(read_journal(root))] == ["2026-12-29-0920-the-bench-lamp"]
