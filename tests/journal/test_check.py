"""The gate of the automatic Journal PRs: one new entry and nothing else."""

import subprocess
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from trama.config import Policy
from trama.git import Change, GitRepository
from trama.journal.add import NewEntry, add
from trama.journal.check import check
from trama.journal.entries import EntryError, Header, render

PATH = "memory/journal/2026/12/29/2300-nightly-check.md"
POLICY = Policy(ZoneInfo("America/New_York"))
AT = datetime(2026, 12, 29, 23, 0, tzinfo=POLICY.timezone)
KEY = "nightly-check@2026-12-29T23:00"
NOW = AT.replace(minute=5)
TEXT = render(
    "Nightly Check · 23:00",
    Header("2026-12-29-2300-nightly-check", AT, "routine/nightly-check", KEY),
    "All quiet.",
)


@dataclass
class FakeRepository:
    """A Repository held in memory: the changes of the PR and the Journal at base."""

    changed: list[Change]
    files: dict[str, str] = field(default_factory=dict)
    base_journal: dict[str, str] = field(default_factory=dict)

    def changes(self, base: str, head: str) -> list[Change]:
        return self.changed

    def journal(self, commit: str) -> Mapping[str, str]:
        return self.base_journal

    def read(self, commit: str, path: str) -> str:
        return self.files[path]

    def merge_base(self, base: str, head: str) -> str:
        return base


def test_one_new_entry_passes() -> None:
    repository = FakeRepository([Change("A", PATH, "100644")], {PATH: TEXT})
    assert check(repository, "main", "pr", NOW, POLICY).id == "2026-12-29-2300-nightly-check"


@pytest.mark.parametrize(
    ("changed", "message"),
    [
        ([], "single file"),
        ([Change("A", PATH, "100644"), Change("A", "README.md", "100644")], "single file"),
        ([Change("M", PATH, "100644")], "only adds"),
        ([Change("D", PATH, "000000")], "only adds"),
        ([Change("A", PATH, "100755")], "regular file"),
        ([Change("A", PATH, "120000")], "regular file"),
    ],
)
def test_anything_else_is_refused(changed: list[Change], message: str) -> None:
    with pytest.raises(EntryError, match=message):
        check(FakeRepository(changed, {PATH: TEXT}), "main", "pr", NOW, POLICY)


def test_a_retry_of_the_same_occurrence_is_refused() -> None:
    other = PATH.replace("nightly-check", "nightly-check-again")
    retry = TEXT.replace("2300-nightly-check", "2300-nightly-check-again").replace(
        "## Nightly Check", "## Nightly Check again"
    )
    repository = FakeRepository([Change("A", other, "100644")], {other: retry}, {PATH: TEXT})
    with pytest.raises(EntryError, match=f"the key {KEY} is already recorded"):
        check(repository, "main", "pr", NOW, POLICY)


def test_a_path_that_main_gained_after_the_branch_is_refused() -> None:
    # Added since the merge base, but main now has a legacy entry at the same path whose
    # title, and so whose id, differs: the id check alone would let it through.
    legacy = "## Nightly Check on the porch · 23:00\n\nOther text.\n"
    repository = FakeRepository([Change("A", PATH, "100644")], {PATH: TEXT}, {PATH: legacy})
    with pytest.raises(EntryError, match="already exists at base"):
        check(repository, "main", "pr", NOW, POLICY)


def git(root: Path, *args: str) -> str:
    return subprocess.check_output(["git", *args], cwd=root, text=True).strip()


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "config", "user.name", "Test")
    git(tmp_path, "config", "user.email", "test@example.invalid")
    git(tmp_path, "config", "commit.gpgsign", "false")
    (tmp_path / "README.md").write_text("test\n")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-qm", "base")
    return tmp_path


def write_entry(repo: Path, branch: str, title: str, at: str, key: str | None = None) -> None:
    git(repo, "switch", "-q", "-c", branch, "main")
    when = datetime.fromisoformat(at)
    (repo / "memory/journal").mkdir(parents=True, exist_ok=True)
    add(repo, NewEntry(title, "Text.", when, "routine/nightly-check", key), NOW, POLICY)
    git(repo, "add", ".")
    git(repo, "commit", "-qm", title)


def test_entries_written_at_the_same_time_both_pass(repo: Path) -> None:
    write_entry(repo, "first", "Nightly Check", "2026-12-29T23:00")
    write_entry(repo, "second", "Family", "2026-12-29T23:01")
    git(repo, "switch", "-q", "main")
    git(repo, "merge", "-q", "--ff-only", "first")
    # The second PR is based on the old main and is still accepted, with no conflict.
    assert check(GitRepository(repo), "main", "second", NOW, POLICY).id == "2026-12-29-2301-family"


def test_a_retry_is_compared_with_main_as_it_is_now(repo: Path) -> None:
    write_entry(repo, "first", "Nightly Check", "2026-12-29T23:00", KEY)
    write_entry(repo, "repeated", "Nightly Check once more", "2026-12-29T23:00", KEY)
    git(repo, "switch", "-q", "main")
    git(repo, "merge", "-q", "--ff-only", "first")
    with pytest.raises(EntryError, match="is already recorded"):
        check(GitRepository(repo), "main", "repeated", NOW, POLICY)


def test_git_lists_a_change_to_an_existing_file(repo: Path) -> None:
    git(repo, "switch", "-q", "-c", "edit", "main")
    (repo / "README.md").write_text("changed\n")
    git(repo, "commit", "-qam", "edit")
    assert GitRepository(repo).changes("main", "edit") == [Change("M", "README.md", "100644")]


def test_the_descriptions_of_the_journal_are_not_read_at_a_commit(repo: Path) -> None:
    for name in ("memory/journal/README.md", "memory/journal/2026/12/29/TEMPLATE.md"):
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text("## Template · 09:00\n\nHow to write.\n")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "templates")
    assert GitRepository(repo).journal("main") == {}
