"""Test support: a memory repository with one day to dream, committed in git."""

import subprocess
from datetime import date
from pathlib import Path
from typing import Any

from trama.config import load
from trama.dream.context import Round, prepare
from trama.journal.add import read_journal
from trama.journal.entries import entries
from trama_toml import configure

J = "memory/journal/2026/12"
NOON = f"{J}/28/1200-lunch.md"
NIGHT = f"{J}/28/2200-night.md"
DAY_28 = f"{J}/2026-12-28.md"
NOON_ID = "2026-12-28-1200-lunch"
NIGHT_ID = "2026-12-28-2200-night"
MORNING_ID = "2026-12-28-morning"
OLD_ID = "2026-12-20-rain"
NOW = "2026-12-29T10:00-05:00"


def entry(title: str, clock: str, id: str, text: str, fixes: str | None = None) -> str:
    extra = f" fixes={fixes}" if fixes else ""
    at = f"2026-12-28T{clock}-05:00"
    return f"## {title} · {clock}\n<!-- journal id={id} at={at} by=s{extra} -->\n\n{text}\n"


def git(root: Path, *args: str) -> str:
    done = subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)
    return done.stdout.decode().strip()


def write_dream_tree(root: Path) -> Path:
    """A day to dream (2026-12-28), an older day, today, one note and the context files."""
    files = {
        "memory/journal/2026/12/2026-12-20.md": "## Rain\n\nIt rained.\n",
        DAY_28: "## Morning\n\nCoffee.\n",
        NOON: entry("Lunch", "12:00", NOON_ID, "Pumpkin soup."),
        NIGHT: entry("Night", "22:00", NIGHT_ID, "It was drizzle, not rain.", fixes=OLD_ID),
        "memory/journal/2026/12/29/0900-today.md": "## Today · 09:00\n\nStill writing.\n",
        "memory/knowledge/README.md": "# Index\n",
        "memory/knowledge/soup.md": f"# Soup\n\nI like soup.\n\n- journal:{MORNING_ID}\n",
        "AGENTS.md": "# Agents\n",
        "MEMORY.md": "One.\n§\nTwo.\n",
        "USER.md": "John Doe.\n",
    }
    for path, text in files.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(text, encoding="utf-8")
    configure(root)
    git(root, "init", "-q", "-b", "main")
    git(root, "-c", "user.name=T", "-c", "user.email=t@example.invalid", "add", ".")
    git(root, "-c", "user.name=T", "-c", "user.email=t@example.invalid", "commit", "-qm", "b")
    return root


def answer(**changes: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "format": 1,
        "day": "2026-12-28",
        "summary": "I learned about the soup and corrected the rain.",
        "operations": [],
    }
    return base | changes


def op(kind: str, **fields: Any) -> dict[str, Any]:
    return {"op": kind, "reason": "just because", "sources": [NOON_ID]} | fields


def round_of(repo: Path, **kwargs: Any) -> Round:
    return prepare(repo, load(repo), date(2026, 12, 28), **kwargs)


def ids(repo: Path) -> set[str]:
    return {e.id for e in entries(read_journal(repo))}
