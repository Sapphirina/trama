"""Titles, headers and stable ids of Journal entries, and the rules for a new entry."""

from dataclasses import replace
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

from trama.config import Policy
from trama.journal.compaction import close
from trama.journal.entries import (
    EntryError,
    Header,
    Title,
    check_new,
    check_recent,
    entries,
    entry_path,
    parse_header,
    parse_title,
    render,
    slugify,
)

DAY = date(2026, 12, 5)
# The SPEC's longest slug.
SLUG_LENGTH = 60
POLICY = Policy(ZoneInfo("America/New_York"))
AT = datetime(2026, 12, 5, 9, 20, tzinfo=POLICY.timezone)
PATH = "memory/journal/2026/12/05/0920-the-bench-lamp.md"
HEADER = Header("2026-12-05-0920-the-bench-lamp", AT, "session/claude-code")
TEXT = render("The bench lamp · 09:20", HEADER, "I moved the lamp.")


def test_title_with_and_without_a_time() -> None:
    assert parse_title("## Nightly Check · 23:00") == Title("Nightly Check", "23:00")
    assert parse_title("## First entry") == Title("First entry", None)
    assert parse_title("Text") is None


def test_header_round_trip() -> None:
    header = Header(HEADER.id, AT, "routine/nightly-check", "nightly-check@2026-12-05T09:20", None)
    assert parse_header(header.render()) == header
    assert header.render() == (
        "<!-- journal id=2026-12-05-0920-the-bench-lamp at=2026-12-05T09:20-05:00 "
        "by=routine/nightly-check key=nightly-check@2026-12-05T09:20 -->"
    )
    assert parse_header("Plain text") is None


@pytest.mark.parametrize(
    ("line", "message"),
    [
        ("<!-- journal id=x at=2026-12-05T09:20-05:00 by=x -->", "invalid id"),
        ("<!-- journal at=2026-12-05T09:20-05:00 by=x -->", "missing fields"),
        (f"<!-- journal id={HEADER.id} at=2026-12-05T09:20 by=x -->", "offset"),
        (f"<!-- journal id={HEADER.id} at=yesterday by=x -->", "date and time"),
        (f"<!-- journal id={HEADER.id} at=2026-12-05T09:20-05:00 by=X Y -->", "invalid field"),
        (f"<!-- journal id={HEADER.id} id={HEADER.id} at=x by=x -->", "repeated"),
        ("<!-- journal", "out of format"),
    ],
)
def test_malformed_header(line: str, message: str) -> None:
    with pytest.raises(EntryError, match=message):
        parse_header(line)


def test_slug_is_ascii_and_short() -> None:
    assert slugify("Café, naïve & Light!") == "cafe-naive-light"
    assert len(slugify(" ".join(["word"] * 20))) <= SLUG_LENGTH
    assert slugify("🌙") == ""


def test_entry_path_and_render() -> None:
    assert entry_path(DAY, Title("The bench lamp", "09:20")) == PATH
    assert (f"## The bench lamp · 09:20\n{HEADER.render()}\n\nI moved the lamp.\n") == TEXT


def test_entries_without_header_get_an_id_from_day_and_title() -> None:
    files = {
        "memory/journal/2026/12/2026-12-04.md": (
            "## Record · 10:00\n\nOne.\n\n## Record · 10:00\n\nTwo.\n\n## 🌙\n\nThree.\n"
        ),
        "memory/journal/2026/11/2026-11-30.md": "## No time\n\nFour.\n",
    }
    assert sorted(e.id for e in entries(files)) == [
        "2026-11-30-no-time",
        "2026-12-04-1000-record",
        "2026-12-04-1000-record~2",
        "2026-12-04-entry",
    ]


def test_ids_survive_the_compaction() -> None:
    files = {
        PATH: TEXT,
        "memory/journal/2026/12/05/1000-no-header.md": "## No header · 10:00\n\nText.\n",
    }
    compacted = close(files, list(files))
    assert list(compacted) == ["memory/journal/2026/12/2026-12-05.md"]
    before = [(e.id, e.text) for e in entries(files)]
    assert [(e.id, e.text) for e in entries(compacted)] == before


def test_colliding_ids_keep_their_entry_through_the_close() -> None:
    # The entry file sorts before the day file by path, but is appended after it.
    files = {
        "memory/journal/2026/12/05/0920-report.md": "## Report · 09:20\n\nFrom the folder.\n",
        "memory/journal/2026/12/2026-12-05.md": "## Report · 09:20\n\nFrom the day.\n",
    }
    compacted = close(files, ["memory/journal/2026/12/05/0920-report.md"])
    before = {e.id: e.text for e in entries(files)}
    assert before["2026-12-05-0920-report"].endswith("From the day.")
    assert {e.id: e.text for e in entries(compacted)} == before


def test_two_headers_with_the_same_id_are_an_error() -> None:
    files = {PATH: TEXT, "memory/journal/2026/12/2026-12-05.md": TEXT}
    with pytest.raises(EntryError, match="repeated id"):
        entries(files)


def test_a_malformed_header_in_a_recorded_file_reads_as_no_header() -> None:
    day = "memory/journal/2026/12/2026-12-04.md"
    files = {PATH: TEXT, day: "## Note · 10:00\n<!-- journal note -->\n\nText.\n"}
    found = {e.id: e for e in entries(files)}
    assert sorted(found) == ["2026-12-04-1000-note", HEADER.id]
    assert found["2026-12-04-1000-note"].header is None


def test_a_malformed_header_in_a_new_entry_is_refused() -> None:
    with pytest.raises(EntryError, match="header out of format"):
        check_new(PATH, TEXT.replace(HEADER.render(), "<!-- journal-->"), [], AT, POLICY)


def test_a_valid_new_entry() -> None:
    entry = check_new(PATH, TEXT, [], AT, POLICY)
    assert (entry.id, entry.day, entry.header) == (HEADER.id, DAY, HEADER)


def test_a_new_entry_may_hold_a_closed_code_block() -> None:
    text = TEXT + "\n```md\n## not a title\n```\n"
    assert check_new(PATH, text, [], AT, POLICY).id == HEADER.id


def _with(**changes: object) -> Header:
    return replace(HEADER, **changes)


@pytest.mark.parametrize(
    ("path", "text", "message"),
    [
        ("memory/knowledge/note.md", TEXT, "the entry belongs in"),
        ("memory/journal/2026/12/2026-12-05.md", TEXT, "YYYY/MM/DD"),
        (PATH, TEXT.rstrip("\n"), "line break"),
        (PATH, TEXT + "\n## Another · 10:00\n\nMore.\n", "single title"),
        # An open fence would swallow the title of the entry after it in the day file.
        (PATH, TEXT + "\n```\nunclosed\n", "code block open"),
        (PATH, TEXT.replace(" · 09:20", ""), "## Title · HH:MM"),
        (PATH, TEXT.replace(HEADER.render() + "\n", ""), "header is missing"),
        (PATH, TEXT.replace("\n\nI moved", "\nI moved"), "blank line"),
        (PATH.replace("0920-the-", "0920-a-"), TEXT, "does not match the file"),
        (
            PATH,
            render("The bench lamp · 09:20", _with(at=AT.replace(hour=10)), "Text."),
            "disagree",
        ),
        (
            PATH,
            render(
                "The bench lamp · 09:20",
                # 10:20 at -04:00 is 09:20 in New York: the clock agrees, the offset does not.
                _with(at=datetime.fromisoformat("2026-12-05T10:20-04:00")),
                "Text.",
            ),
            "outside the time zone",
        ),
        (
            PATH,
            render("The bench lamp · 09:20", _with(fixes="2026-01-01-nothing"), "x"),
            "errata",
        ),
    ],
)
def test_an_invalid_new_entry(path: str, text: str, message: str) -> None:
    with pytest.raises(EntryError, match=message):
        check_new(path, text, [], AT, POLICY)


def test_a_new_entry_cannot_repeat_an_id_or_a_key() -> None:
    keyed = render("The bench lamp · 09:20", _with(key="k@1"), "Text.")
    recorded = entries({PATH: keyed})
    with pytest.raises(EntryError, match="an entry with the id"):
        check_new(PATH, TEXT, recorded, AT, POLICY)
    other = "memory/journal/2026/12/05/0920-something-else.md"
    header = _with(id="2026-12-05-0920-something-else", key="k@1")
    with pytest.raises(EntryError, match="the key k@1 is already recorded"):
        check_new(other, render("Something else · 09:20", header, "Text."), recorded, AT, POLICY)


def test_an_errata_points_to_an_entry_that_exists() -> None:
    other = "memory/journal/2026/12/05/0920-correction.md"
    header = _with(id="2026-12-05-0920-correction", fixes=HEADER.id)
    entry = check_new(
        other, render("Correction · 09:20", header, "Text."), entries({PATH: TEXT}), AT, POLICY
    )
    assert entry.header is not None and entry.header.fixes == HEADER.id


@pytest.mark.parametrize(
    ("at", "now", "message"),
    [
        ("2026-12-05T09:20-05:00", "2026-12-05T09:20-05:00", None),
        ("2026-12-04T23:58-05:00", "2026-12-05T00:30-05:00", None),
        ("2026-12-03T23:59-05:00", "2026-12-05T00:01-05:00", "from 2026-12-04 on"),
        ("2026-12-05T09:30-05:00", "2026-12-05T09:20-05:00", "in the future"),
        # 01:00 UTC on the 5th is still the 4th in New York, so it is yesterday.
        ("2026-12-05T01:00+00:00", "2026-12-05T23:00-05:00", None),
    ],
)
def test_a_new_entry_is_from_today_or_yesterday(at: str, now: str, message: str | None) -> None:
    moment, clock = datetime.fromisoformat(at), datetime.fromisoformat(now)
    if message is None:
        check_recent(moment, clock, POLICY)
    else:
        with pytest.raises(EntryError, match=message):
            check_recent(moment, clock, POLICY)


def test_an_old_entry_is_refused_even_when_well_formed() -> None:
    with pytest.raises(EntryError, match="a correction is an entry of today"):
        check_new(PATH, TEXT, [], AT.replace(day=8), POLICY)
