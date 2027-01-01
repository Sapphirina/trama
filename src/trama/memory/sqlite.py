"""How recall opens SQLite: in defensive mode, with one FTS5 tokenizer for every table.

The search over the files and the persistent index must rank alike, so both build their
FTS5 tables with TOKENIZER and open their databases with connect.
"""

import sqlite3
from collections.abc import Generator
from contextlib import closing, contextmanager
from pathlib import Path

from trama.memory.records import RecallError

TOKENIZER = "unicode61 remove_diacritics 2"


@contextmanager
def connect(database: str | Path, *, uri: bool = False) -> Generator[sqlite3.Connection]:
    """Open database in defensive mode, closed when the with block ends.

    Args:
        database: a file, ":memory:", or a file: URI when uri is set.
        uri: read database as a URI, as sqlite3.connect does.

    Raises:
        RecallError: this Python's SQLite has no defensive mode.
    """
    if not hasattr(sqlite3, "SQLITE_DBCONFIG_DEFENSIVE"):
        raise RecallError("this Python's SQLite has no defensive mode")
    with closing(sqlite3.connect(database, uri=uri)) as db:
        db.setconfig(sqlite3.SQLITE_DBCONFIG_DEFENSIVE, True)  # noqa: FBT003 - sqlite3 takes the flag positionally.
        yield db
