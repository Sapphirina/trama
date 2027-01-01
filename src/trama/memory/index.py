"""The persistent SQLite FTS5 index of the notes and the Journal entries.

The index is a deterministic projection: it is rebuilt from the files and identified by
a digest of their content (the revision), and it holds nothing the files do not. A stamp of
the files' metadata tells cheaply whether an index still matches the files beside it.
"""

import hashlib
import os
import sqlite3
from collections.abc import Mapping
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal, TypedDict

from trama.memory.records import Level, RecallError, Record, load_records, source_files
from trama.memory.search import (
    MAX_QUERY_LENGTH,
    MAX_RESULT_CHARS,
    MAX_RESULTS,
    Evidence,
    match_expression,
    query_terms,
    render_evidence,
)
from trama.memory.sqlite import TOKENIZER, connect
from trama.paths import inside

# 2: Journal records are identified by their stable entry id.
INDEX_SCHEMA_VERSION = 2
# One FTS5 table per query scope. The index builder creates them; this module reads them.
FTS_TABLES: dict[Level | None, str] = {
    "L2": "knowledge_fts",
    "L3": "journal_fts",
    None: "memory_fts",
}
_RECORD_COLUMNS = "id, level, path, first, last, body"


def _rank(db: sqlite3.Connection, text: str, level: Level | None) -> list[Record]:
    level_filter = " AND level = ?" if level else ""
    exact = db.execute(
        f"SELECT {_RECORD_COLUMNS} FROM records WHERE id = ?{level_filter}",
        (text.strip().casefold(), *([level] if level else [])),
    ).fetchone()
    if exact:
        return [Record(*exact)]

    match = match_expression(text)
    if not match:
        return []
    table = FTS_TABLES[level]
    select = ", ".join(f"r.{column}" for column in _RECORD_COLUMNS.split(", "))
    rows = db.execute(
        f"SELECT {select} FROM {table} JOIN records AS r ON r.rowid = {table}.rowid "
        f"WHERE {table} MATCH ? ORDER BY {table}.rank, r.id LIMIT ?",
        (match, MAX_RESULTS),
    )
    return [Record(*row) for row in rows]


def query_index(
    text: str,
    database: Path,
    *,
    level: Level | None = None,
    expected_revision: str | None = None,
) -> list[Evidence]:
    """Return cited passages from a read-only, current L2/L3 snapshot."""
    if not text.strip() or len(text) > MAX_QUERY_LENGTH:
        raise RecallError(f"a query has 1 to {MAX_QUERY_LENGTH} characters")
    uri = database.resolve(strict=True).as_uri() + "?mode=ro"
    with connect(uri, uri=True) as db:
        db.execute("BEGIN")
        if db.execute("PRAGMA user_version").fetchone()[0] != INDEX_SCHEMA_VERSION:
            raise RecallError("unsupported index schema")
        if expected_revision is not None:
            snapshot = db.execute("SELECT revision FROM snapshot").fetchone()
            if snapshot != (expected_revision,):
                raise RecallError("the index revision changed")
        return render_evidence(
            _rank(db, text, level),
            limit=MAX_RESULTS,
            budget=MAX_RESULT_CHARS,
            terms=query_terms(text),
        )


DATABASE = Path(".local/memory.sqlite")


class RebuildResult(TypedDict):
    """Result of building and verifying an index snapshot."""

    status: Literal["rebuilt"]
    path: str
    revision: str
    records: dict[str, int]


def source_stamp(root: Path, *, content: bool = False) -> str:
    """Fingerprint the L2/L3 sources by metadata, or by content for the index revision."""
    root = root.resolve(strict=True)
    digest = hashlib.sha256()
    for path, info in source_files(root):
        digest.update(os.fsencode(path.relative_to(root)) + b"\0")
        if content:
            digest.update(hashlib.sha256(path.read_bytes()).digest())
        else:
            digest.update(f"{info.st_size}:{info.st_mtime_ns}:{info.st_ctime_ns}\0".encode())
    return digest.hexdigest()


def current_index(root: Path) -> str | None:
    """Return the revision of the persistent index if it matches the current sources.

    An index behind a symbolic link is not the repository's, and counts as missing.
    """
    try:
        database = inside(root.resolve(), DATABASE)
        if not database.is_file():
            return None
        with connect(database.as_uri() + "?mode=ro", uri=True) as db:
            if db.execute("PRAGMA user_version").fetchone()[0] != INDEX_SCHEMA_VERSION:
                return None
            stamp, revision = db.execute("SELECT stamp, revision FROM snapshot").fetchone()
        if stamp == source_stamp(root):
            return revision
    except OSError, ValueError, TypeError, sqlite3.Error:
        return None
    return None


def _write_index(
    database: Path, records: Mapping[str, Record], *, stamp: str, revision: str
) -> None:
    """Create a verified FTS5 index of the records in a new database file."""
    database.touch(mode=0o600)
    with connect(database) as db, db:
        db.execute(f"PRAGMA user_version = {INDEX_SCHEMA_VERSION}")
        db.execute("CREATE TABLE snapshot(stamp TEXT NOT NULL, revision TEXT NOT NULL)")
        db.execute("INSERT INTO snapshot VALUES (?, ?)", (stamp, revision))
        db.execute(
            "CREATE TABLE records (id TEXT NOT NULL UNIQUE, level TEXT NOT NULL "
            "CHECK (level IN ('L2', 'L3')), path TEXT NOT NULL, first INTEGER NOT NULL, "
            "last INTEGER NOT NULL, body TEXT NOT NULL)"
        )
        db.executemany(
            "INSERT INTO records VALUES (?, ?, ?, ?, ?, ?)",
            ((r.id, r.level, r.path, r.first, r.last, r.text) for r in records.values()),
        )
        for level, table in FTS_TABLES.items():
            db.execute(
                f"CREATE VIRTUAL TABLE {table} USING fts5(body, content='', tokenize='{TOKENIZER}')"
            )
            where = " WHERE level = ?" if level else ""
            db.execute(
                f"INSERT INTO {table}(rowid, body) SELECT rowid, body FROM records{where}",
                (level,) if level else (),
            )
            db.execute(f"INSERT INTO {table}({table}) VALUES ('integrity-check')")
        if db.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
            raise RecallError("the new index failed the SQLite integrity check")


def rebuild(root: Path, *, expected_revision: str | None = None) -> RebuildResult:
    """Build and check a new database, then atomically replace the current file."""
    stamp = source_stamp(root)
    revision = source_stamp(root, content=True)
    if expected_revision is not None and expected_revision != revision:
        raise RecallError("the sources differ from the expected revision")
    records = load_records(root)
    counts = {
        level: sum(record.level == level for record in records.values()) for level in ("L2", "L3")
    }
    inside(root, DATABASE.parent).mkdir(mode=0o700, parents=True, exist_ok=True)
    database = inside(root, DATABASE)
    with TemporaryDirectory(prefix="fts5-", dir=database.parent) as temporary:
        candidate = Path(temporary) / database.name
        _write_index(candidate, records, stamp=stamp, revision=revision)
        if stamp != source_stamp(root):
            raise RecallError("the sources changed while the index was rebuilt")
        os.replace(candidate, database)
    return {
        "status": "rebuilt",
        "path": str(DATABASE),
        "revision": revision,
        "records": counts,
    }
