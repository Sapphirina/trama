"""The records recall searches, the local search and its commands."""

import json
from datetime import date
from pathlib import Path

import pytest
from click.testing import CliRunner

from trama.cli import main
from trama.memory.index import DATABASE, current_index, rebuild
from trama.memory.recall import recall
from trama.memory.records import RecallError, load_records
from trama_toml import configure

ENTRY = (
    "## Blue lighthouse · 09:10\n"
    "<!-- journal id=2026-12-27-0910-blue-lighthouse at=2026-12-27T09:10:00-05:00 by=session -->\n"
    "\n"
    "I lit the blue lighthouse on the pier.\n"
)
NOTE = "# Bench\n\nThe lilac lighthouse sits on the bench by the café.\n"


@pytest.fixture
def memory(tmp_path: Path) -> Path:
    """A repository with one note and one dated Journal entry file."""
    entry = tmp_path / "memory/journal/2026/12/27/0910-blue-lighthouse.md"
    entry.parent.mkdir(parents=True)
    entry.write_text(ENTRY, encoding="utf-8")
    note = tmp_path / "memory/knowledge/bench.md"
    note.parent.mkdir(parents=True)
    note.write_text(NOTE, encoding="utf-8")
    (note.parent / "README.md").write_text("# Notes\n", encoding="utf-8")
    return configure(tmp_path)


def test_a_journal_record_is_its_stable_entry_id(memory: Path) -> None:
    records = load_records(memory)
    assert sorted(records) == ["2026-12-27-0910-blue-lighthouse", "bench"]
    entry = records["2026-12-27-0910-blue-lighthouse"]
    assert (entry.level, entry.path, entry.first, entry.last, entry.day) == (
        "L3",
        "memory/journal/2026/12/27/0910-blue-lighthouse.md",
        1,
        4,
        date(2026, 12, 27),
    )
    assert records["bench"].level == "L2"


def test_a_note_cannot_share_an_id_with_an_entry(memory: Path) -> None:
    (memory / "memory/knowledge/2026-12-27-0910-blue-lighthouse.md").write_text("x\n")
    with pytest.raises(RecallError, match="repeated id"):
        load_records(memory)


@pytest.mark.parametrize("name", ["Note.md", "sub/note.md"])
def test_a_note_needs_a_valid_id_at_the_top_of_the_collection(memory: Path, name: str) -> None:
    path = memory / "memory/knowledge" / name
    path.parent.mkdir(exist_ok=True)
    path.write_text("x\n")
    with pytest.raises(RecallError, match="invalid note id"):
        load_records(memory)


def test_a_missing_collection_is_an_error_with_a_message(memory: Path) -> None:
    import shutil

    shutil.rmtree(memory / "memory/knowledge")
    with pytest.raises(RecallError, match="no memory/knowledge"):
        load_records(memory)


def test_a_symlinked_collection_is_refused(memory: Path, tmp_path_factory) -> None:
    elsewhere = tmp_path_factory.mktemp("outside")
    (memory / "memory/knowledge").rename(elsewhere / "knowledge")
    (memory / "memory/knowledge").symlink_to(elsewhere / "knowledge")
    with pytest.raises(RecallError, match="without links"):
        load_records(memory)


def test_recall_reads_the_files_until_the_index_matches_them(memory: Path) -> None:
    found = recall(memory, "lighthouse")
    assert (found.backend, found.revision) == ("files", None)
    assert {hit.id for hit in found.hits} == {"bench", "2026-12-27-0910-blue-lighthouse"}

    revision = rebuild(memory)["revision"]
    found = recall(memory, "lighthouse", level="L3")
    assert (found.backend, found.revision) == ("index", revision)
    assert [hit.id for hit in found.hits] == ["2026-12-27-0910-blue-lighthouse"]

    (memory / "memory/knowledge/bench.md").write_text("# Bench\n\nEmpty.\n")
    assert current_index(memory) is None
    assert recall(memory, "lighthouse", level="L2").hits == []


def test_the_files_and_the_index_ignore_accents_and_case_alike(memory: Path) -> None:
    from_files = recall(memory, "CAFE")
    revision = rebuild(memory)["revision"]
    from_index = recall(memory, "CAFE")
    assert (from_files.backend, from_index.backend) == ("files", "index")
    assert from_index.revision == revision
    assert [hit.id for hit in from_files.hits] == [hit.id for hit in from_index.hits] == ["bench"]


def test_recall_by_day_reads_the_journal_files(memory: Path) -> None:
    rebuild(memory)
    found = recall(memory, "lighthouse", days=(date(2026, 12, 27),))
    assert found.backend == "files"
    assert [hit.id for hit in found.hits] == ["2026-12-27-0910-blue-lighthouse"]
    assert recall(memory, "lighthouse", days=(date(2026, 12, 28),)).hits == []


def _trama(memory: Path, *arguments: str) -> str:
    result = CliRunner().invoke(main, ["--root", str(memory), *arguments])
    assert result.exit_code == 0, result.output
    return result.output


def test_cli_search_prints_each_passage_with_its_lines(memory: Path) -> None:
    assert _trama(memory, "memory", "search", "lighthouse", "-l2") == (
        "bench · L2 · memory/knowledge/bench.md:1-3\n" + NOTE.rstrip() + "\n\n"
    )
    assert _trama(memory, "memory", "search", "Longplayer") == "no evidence\n"


def test_cli_search_with_both_levels_searches_both(memory: Path) -> None:
    found = json.loads(_trama(memory, "memory", "search", "lighthouse", "-l2", "-l3", "--json"))
    assert {hit["level"] for hit in found["hits"]} == {"L2", "L3"}


def test_cli_index_build_then_search_uses_the_index(memory: Path) -> None:
    built = json.loads(_trama(memory, "index", "build"))
    assert (built["path"], built["records"]) == (str(DATABASE), {"L2": 1, "L3": 1})
    found = json.loads(
        _trama(memory, "memory", "search", "lighthouse", "-l3", "--day", "2026-12-27", "--json")
    )
    assert found["backend"] == "files"
    found = json.loads(_trama(memory, "memory", "search", "lighthouse", "-l3", "--json"))
    assert (found["backend"], found["revision"]) == ("index", built["revision"])
    assert found["hits"][0] == {
        "id": "2026-12-27-0910-blue-lighthouse",
        "level": "L3",
        "path": "memory/journal/2026/12/27/0910-blue-lighthouse.md",
        "first": 1,
        "last": 4,
        "text": ENTRY.rstrip(),
    }


def test_cli_search_needs_a_repository(tmp_path: Path) -> None:
    result = CliRunner().invoke(main, ["--root", str(tmp_path), "memory", "search", "lighthouse"])
    assert result.exit_code == 1
    assert "trama.toml" in result.output


def test_cli_index_publish_runs_without_a_repository(tmp_path: Path) -> None:
    """publish runs on the server's host, which has no trama.toml; it refuses a stray archive."""
    archive = tmp_path / "memory.tar.gz"
    archive.write_bytes(b"")
    digests = ["0" * 40, "2026-12-27", "0" * 64, "0" * 64]
    result = CliRunner().invoke(
        main, ["--root", str(tmp_path), "index", "publish", str(archive), *digests]
    )
    assert result.exit_code == 1
    assert "temporary package" in result.output
    assert archive.exists()
