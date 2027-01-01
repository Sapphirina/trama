"""Characterize how the persistent FTS5 index is rebuilt, verified and recognized."""

import sqlite3
from pathlib import Path

import pytest

from trama.memory.index import DATABASE, current_index, rebuild, source_stamp
from trama.memory.records import RecallError


def test_rebuild_reports_counts_and_matches_current_index(memory_root: Path) -> None:
    result = rebuild(memory_root)
    assert result == {
        "status": "rebuilt",
        "path": str(DATABASE),
        "revision": source_stamp(memory_root, content=True),
        "records": {"L2": 1, "L3": 2},
    }
    assert current_index(memory_root) == result["revision"]


def test_rebuild_rejects_an_unexpected_revision(memory_root: Path) -> None:
    with pytest.raises(RecallError, match="the sources differ from the expected revision"):
        rebuild(memory_root, expected_revision="0" * 64)
    assert not (memory_root / DATABASE).exists()


def test_current_index_is_none_without_a_valid_database(memory_root: Path) -> None:
    assert current_index(memory_root) is None
    (memory_root / DATABASE).parent.mkdir()
    (memory_root / DATABASE).write_bytes(b"not sqlite")
    assert current_index(memory_root) is None


def test_current_index_is_none_for_another_schema_version(memory_root: Path) -> None:
    rebuild(memory_root)
    with sqlite3.connect(memory_root / DATABASE) as db:
        db.execute("PRAGMA user_version = 99")
    assert current_index(memory_root) is None
