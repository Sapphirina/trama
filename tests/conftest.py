"""Fixtures shared by the trama tests: a repository root with a trama.toml and a Journal."""

from pathlib import Path

import pytest

from dream_tree import write_dream_tree
from memory_tree import write_memory_tree
from trama_toml import configure


@pytest.fixture
def root(tmp_path: Path) -> Path:
    """A repository root with the tests' trama.toml and an empty Journal."""
    (tmp_path / "memory/journal").mkdir(parents=True)
    return configure(tmp_path)


@pytest.fixture
def memory_root(tmp_path: Path) -> Path:
    """A checkout root with MEMORY.md, USER.md, one note and one daily Journal file."""
    return write_memory_tree(tmp_path)


@pytest.fixture
def dream_root(tmp_path: Path) -> Path:
    """A git repository with entry files of 2026-12-28 to dream; see dream_tree."""
    return write_dream_tree(tmp_path)
