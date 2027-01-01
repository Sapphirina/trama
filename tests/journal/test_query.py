"""Looking entries up: `trama journal list` and `trama journal show` with several ids."""

import json
from datetime import date
from pathlib import Path

import pytest
from click.testing import CliRunner

from trama.cli import main
from trama.journal.entries import EntryError, entries
from trama.journal.query import between, by_ids
from trama_toml import configure

# click's exit code for a wrong call.
USAGE_ERROR = 2


FILES = {
    "memory/journal/2026/12/2026-12-27.md": "## Eve · 21:00\n\nOne.\n",
    "memory/journal/2026/12/28/2300-nightly-check.md": "## Nightly Check · 23:00\n\nTwo.\n",
    "memory/journal/2026/12/28/0900-morning.md": "## Morning · 09:00\n\nThree.\n",
    "memory/journal/2026/12/28/no-time.md": "## No time\n\nFour.\n",
}
ORDER = [
    "2026-12-27-2100-eve",
    "2026-12-28-no-time",
    "2026-12-28-0900-morning",
    "2026-12-28-2300-nightly-check",
]


def test_entries_come_by_day_then_time() -> None:
    assert [e.id for e in between(entries(FILES))] == ORDER


def test_from_a_day_and_one_day() -> None:
    found = entries(FILES)
    assert [e.id for e in between(found, first=date(2026, 12, 28))] == ORDER[1:]
    assert [e.id for e in between(found, only=date(2026, 12, 27))] == ORDER[:1]
    assert between(found, first=date(2026, 12, 29)) == []


def test_by_ids_keeps_the_order_asked_and_names_the_missing() -> None:
    found = entries(FILES)
    assert [e.id for e in by_ids(found, [ORDER[3], ORDER[0]])] == [ORDER[3], ORDER[0]]
    with pytest.raises(EntryError, match="no entry with the id x, y"):
        by_ids(found, [ORDER[0], "x", "y"])


@pytest.fixture
def root(tmp_path: Path) -> Path:
    for path, text in FILES.items():
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text(text, encoding="utf-8")
    return configure(tmp_path)


def test_cli_list(root: Path) -> None:
    result = CliRunner().invoke(
        main, ["--root", str(root), "journal", "list", "--from", "2026-12-28"]
    )
    assert result.exit_code == 0, result.output
    rows = json.loads(result.stdout)
    assert [row["id"] for row in rows] == ORDER[1:]
    assert rows[0] == {
        "id": ORDER[1],
        "day": "2026-12-28",
        "time": None,
        "title": "No time",
        "path": "memory/journal/2026/12/28/no-time.md",
        "by": None,
        "key": None,
        "fixes": None,
    }
    both = CliRunner().invoke(
        main,
        ["--root", str(root), "journal", "list", "--from", "2026-12-28", "--day", "2026-12-28"],
    )
    assert both.exit_code == USAGE_ERROR
    assert "not both" in both.stderr
    wrong = CliRunner().invoke(main, ["--root", str(root), "journal", "list", "--day", "yesterday"])
    assert wrong.exit_code == USAGE_ERROR
    assert "YYYY-MM-DD" in wrong.stderr


def test_cli_show_several(root: Path) -> None:
    result = CliRunner().invoke(main, ["--root", str(root), "journal", "show", ORDER[2], ORDER[0]])
    assert result.exit_code == 0
    assert result.stdout == (
        f"==> {ORDER[2]} · memory/journal/2026/12/28/0900-morning.md <==\n"
        "## Morning · 09:00\n\nThree.\n\n"
        f"==> {ORDER[0]} · memory/journal/2026/12/2026-12-27.md <==\n"
        "## Eve · 21:00\n\nOne.\n"
    )
    assert (
        CliRunner().invoke(main, ["--root", str(root), "journal", "show"]).exit_code == USAGE_ERROR
    )


def test_a_wrong_root_is_an_error_and_not_an_empty_journal(tmp_path: Path) -> None:
    missing = CliRunner().invoke(main, ["--root", str(tmp_path / "nothing"), "journal", "list"])
    assert missing.exit_code == USAGE_ERROR
    unconfigured = CliRunner().invoke(main, ["--root", str(tmp_path), "journal", "list"])
    assert unconfigured.exit_code == 1
    assert "no trama.toml" in unconfigured.stderr
    empty = CliRunner().invoke(main, ["--root", str(configure(tmp_path)), "journal", "list"])
    assert empty.exit_code == 1
    assert "no Journal" in empty.stderr


def test_a_file_out_of_the_format_is_refused(root: Path) -> None:
    wrong = root / "memory/journal/2026/12/05/Wrong.md"
    wrong.parent.mkdir(parents=True)
    wrong.write_text("## Wrong · 09:00\n\nText.\n", encoding="utf-8")
    result = CliRunner().invoke(main, ["--root", str(root), "journal", "list"])
    assert result.exit_code == 1
    assert "invalid entry name in the Journal" in result.stderr
