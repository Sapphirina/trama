"""The read-only MCP tool that queries the published memory snapshot."""

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Annotated, Literal

from fastmcp.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

from trama.memory.index import DATABASE, current_index, query_index
from trama.memory.records import Level
from trama.memory.search import (
    MAX_QUERY_LENGTH,
    MAX_RESULTS,
    Evidence,
    query_journal_days,
)


@dataclass(frozen=True, slots=True)
class QueryResult:
    """What the memory tool returns: the excerpts found, and which index found them."""

    status: Literal["OK", "NO_EVIDENCE"]
    backend: Literal["sqlite_fts5_persistent", "markdown_fallback"]
    index_revision: str | None
    hits: list[Evidence]


TOOL = "query_memory"
QUERY_ANNOTATIONS = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False)


def memory_search_tool(
    root: Path, current: Callable[[Path], str | None] = current_index
) -> Callable[..., QueryResult]:
    """Bind the memory tool to the published snapshot that root points to.

    current gives the revision of the index that matches a snapshot's files, if any.
    """
    root = root.absolute()

    def search_memory(
        question: Annotated[str, Field(min_length=1, max_length=MAX_QUERY_LENGTH)],
        level: Level | None = None,
        annotation_dates: Annotated[
            list[date] | None,
            Field(max_length=MAX_RESULTS, description="Annotation dates of the Journal (L3)."),
        ] = None,
        *,
        require_index: Annotated[
            bool, Field(description="Fail if the query cannot use the persistent index.")
        ] = False,
    ) -> QueryResult:
        """Query the memory's KnowledgeDB (L2) and Journal (L3) and get citable excerpts.

        Without a level, query L2 and L3. Use dates only to filter the Journal by
        annotation date. The backend field tells how the query was served.
        """
        if require_index and annotation_dates:
            raise ToolError(
                "RECALL_FAILURE · the persistent index serves queries without annotation dates."
            )
        # Resolve once per request so activation cannot mix files from two snapshots.
        query_root = root.resolve()
        active_revision = current(query_root)
        if active_revision is None:
            raise ToolError("RECALL_FAILURE · no published revision of the memory is available.")

        try:
            if annotation_dates:
                # The index has no annotation dates; these queries read the snapshot files.
                revision = None
                hits = query_journal_days(
                    question, query_root, tuple(annotation_dates), level=level
                )
            else:
                revision = active_revision
                hits = query_index(
                    question, query_root / DATABASE, level=level, expected_revision=revision
                )
        except OSError, ValueError, RuntimeError, sqlite3.Error:
            raise ToolError("RECALL_FAILURE · could not query the memory.") from None

        if current(query_root) != active_revision:
            raise ToolError("RECALL_FAILURE · the sources changed during the query. Try again.")
        return QueryResult(
            status="OK" if hits else "NO_EVIDENCE",
            backend="sqlite_fts5_persistent" if revision else "markdown_fallback",
            index_revision=revision,
            hits=hits,
        )

    return search_memory
