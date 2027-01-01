"""Exercise the query_memory tool on a published snapshot, without HTTP or auth."""

from collections.abc import Callable
from datetime import date
from pathlib import Path

import pytest
from fastmcp.exceptions import ToolError

from memory_tree import JOURNAL_FILE, NOTE_FILE
from trama.memory.index import DATABASE, rebuild
from trama.server.query_tool import QueryResult, memory_search_tool

DAY = date(2026, 12, 5)


@pytest.fixture
def revision(memory_root: Path) -> str:
    return rebuild(memory_root)["revision"]


@pytest.fixture
def tool(memory_root: Path) -> Callable[..., QueryResult]:
    return memory_search_tool(memory_root)


def test_index_query_reports_revision_and_citation(
    memory_root: Path, revision: str, tool: Callable[..., QueryResult]
) -> None:
    database = memory_root / DATABASE
    before = (database.stat().st_mtime_ns, database.read_bytes())
    result = tool("Which lighthouse was used?", level="L2", require_index=True)
    assert (result.status, result.backend, result.index_revision) == (
        "OK",
        "sqlite_fts5_persistent",
        revision,
    )
    (hit,) = result.hits
    assert (hit.path, hit.level, hit.first, hit.last) == (NOTE_FILE.as_posix(), "L2", 1, 1)
    assert (database.stat().st_mtime_ns, database.read_bytes()) == before


def test_no_match_is_no_evidence(revision: str, tool: Callable[..., QueryResult]) -> None:
    result = tool("Longplayer")
    assert (result.status, result.hits) == ("NO_EVIDENCE", [])


def test_missing_or_stale_snapshot_is_a_recall_failure(
    memory_root: Path, tool: Callable[..., QueryResult]
) -> None:
    with pytest.raises(ToolError, match="no published revision"):
        tool("lighthouse")
    rebuild(memory_root)
    (memory_root / NOTE_FILE).write_text("Yellow lighthouse on the bench.\n", encoding="utf-8")
    with pytest.raises(ToolError, match="no published revision"):
        tool("lighthouse")


def test_annotation_date_reads_the_journal_files(
    revision: str, tool: Callable[..., QueryResult]
) -> None:
    with pytest.raises(ToolError, match="queries without annotation dates"):
        tool("lighthouse", annotation_dates=[DAY], require_index=True)
    result = tool("lighthouse", annotation_dates=[DAY])
    assert (result.backend, result.index_revision) == ("markdown_fallback", None)
    assert {hit.path for hit in result.hits} == {JOURNAL_FILE.as_posix()}
    assert tool("lighthouse", annotation_dates=[date(2026, 12, 6)]).status == "NO_EVIDENCE"


@pytest.mark.parametrize(
    "arguments",
    [
        {"question": "lighthouse", "level": "L2", "annotation_dates": [DAY]},
        {"question": "   "},
    ],
)
def test_invalid_queries_are_recall_failures(
    revision: str, tool: Callable[..., QueryResult], arguments: dict
) -> None:
    with pytest.raises(ToolError, match="could not query the memory"):
        tool(**arguments)


def test_revision_disagreement_cannot_produce_a_receipt(memory_root: Path, revision: str) -> None:
    tool = memory_search_tool(memory_root, current=lambda _root: "0" * 64)
    with pytest.raises(ToolError, match="RECALL_FAILURE"):
        tool("lighthouse", level="L2", require_index=True)
