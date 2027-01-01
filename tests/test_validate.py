"""The gate: trama validate --expect entry|dream, on real git commits."""

import json
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from click.testing import CliRunner

from trama.cli import main
from trama.config import load, parse
from trama.dream.answer import parse as parse_answer
from trama.dream.apply import apply
from trama.dream.context import prepare
from trama.git import GitRepository
from trama.journal.add import read_journal
from trama.journal.entries import entries
from trama.validate import GateError, check_dream
from trama_toml import TRAMA_TOML, configure

J = "memory/journal/2026/12"
NOON = f"{J}/28/1200-lunch.md"
NIGHT = f"{J}/28/2200-night.md"
DAY_28 = f"{J}/2026-12-28.md"
NOON_ID = "2026-12-28-1200-lunch"
NIGHT_ID = "2026-12-28-2200-night"
NOW = datetime.fromisoformat("2026-12-29T10:00-05:00")


def entry(title: str, clock: str, id: str, text: str) -> str:
    at = f"2026-12-28T{clock}-05:00"
    return f"## {title} · {clock}\n<!-- journal id={id} at={at} by=s -->\n\n{text}\n"


def git(root: Path, *args: str) -> str:
    who = ["-c", "user.name=T", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false"]
    done = subprocess.run(["git", *who, "-C", str(root), *args], check=True, capture_output=True)
    return done.stdout.decode().strip()


def write(root: Path, files: dict[str, str]) -> None:
    for path, text in files.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(text, encoding="utf-8")


def commit(root: Path, message: str = "c") -> str:
    git(root, "add", "-A")
    git(root, "commit", "-qm", message)
    return git(root, "rev-parse", "HEAD")


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    write(
        tmp_path,
        {
            DAY_28: "## Morning\n\nCoffee.\n",
            NOON: entry("Lunch", "12:00", NOON_ID, "Soup."),
            NIGHT: entry("Night", "22:00", NIGHT_ID, "Moon."),
            f"{J}/27/0900-yesterday.md": "## Yesterday · 09:00\n\nOld.\n",
            "memory/knowledge/soup.md": "# Soup\n\n- journal:2026-12-28-morning\n",
            "AGENTS.md": "# Agents\n",
            "SOUL.md": "# Soul\n",
            "MEMORY.md": "One.\n§\nTwo.\n",
            "USER.md": "John Doe.\n",
        },
    )
    configure(tmp_path)
    git(tmp_path, "init", "-q", "-b", "main")
    commit(tmp_path, "base")
    git(tmp_path, "switch", "-q", "-c", "dream")
    return tmp_path


def dream(repo: Path, operations: list[dict[str, Any]] | None = None) -> str:
    """Make a real dream round of December 28 in the working tree and commit it."""
    from datetime import date

    round = prepare(repo, load(repo), date(2026, 12, 28))
    ids = {e.id for e in entries(read_journal(repo))}
    data = {"format": 1, "day": "2026-12-28", "summary": "Soup.", "operations": operations or []}
    apply(repo, round, parse_answer(data, round, ids))
    return commit(repo, "dream")


def gate(repo: Path) -> Any:
    return check_dream(GitRepository(repo), "main", "dream", NOW, parse(TRAMA_TOML))


def test_a_real_round_passes(repo: Path) -> None:
    note = f"# Moon\n\nFull moon.\n\n- journal:{NIGHT_ID}\n"
    dream(
        repo,
        [
            {"op": "write_note", "id": "moon", "text": note, "reason": "r", "sources": [NIGHT_ID]},
            {
                "op": "add_entry",
                "file": "MEMORY.md",
                "text": "Three.",
                "reason": "r",
                "sources": [NOON_ID],
            },
            {"op": "retire_note", "id": "soup", "reason": "r", "sources": [NOON_ID]},
        ],
    )
    accepted = gate(repo)
    assert (accepted.day.isoformat(), accepted.closed) == ("2026-12-28", (NOON_ID, NIGHT_ID))


def test_the_cli_reads_the_trama_toml_of_base(repo: Path) -> None:
    dream(repo)
    args = ["--root", str(repo), "validate", "--expect", "dream"]
    result = CliRunner().invoke(main, [*args, "main", "dream"], obj=NOW)
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout) == {
        "kind": "dream",
        "day": "2026-12-28",
        "closed": [NOON_ID, NIGHT_ID],
    }
    entry_kind = CliRunner().invoke(main, [*args[:-1], "entry", "main", "dream"])
    assert entry_kind.exit_code == 1 and "single file" in entry_kind.stderr


@pytest.mark.parametrize(
    ("tamper", "message"),
    [
        ({"SOUL.md": "# Another soul\n"}, "does not change SOUL.md"),
        (
            {"trama.toml": TRAMA_TOML.replace("accept_days = 1", "accept_days = 9")},
            "does not change trama.toml",
        ),
        ({"src/x.py": "print()\n"}, "does not change src/x.py"),
        ({DAY_28: "## Morning\n\nTea.\n"}, "loose files appended at the end"),
        ({"USER.md": "x" * 1400}, "above the limit of 1375"),
        ({"memory/knowledge/new.md": "# New\n\nNo source.\n"}, "does not cite the Journal"),
        ({"memory/knowledge/new.md": "# New\n\n- journal:2026-01-01-x\n"}, "do not exist"),
        ({"MEMORY.md": "One.\n§\nTwo, journal:2026-01-01-x.\n"}, "MEMORY.md cites ids"),
        (
            {f"{J}/28/2300-extra.md": entry("Extra", "23:00", "2026-12-28-2300-extra", "x")},
            "only closes loose files",
        ),
    ],
)
def test_a_round_that_does_more_is_refused(
    repo: Path, tamper: dict[str, str], message: str
) -> None:
    dream(repo)
    write(repo, tamper)
    commit(repo, "more")
    with pytest.raises(GateError, match=message):
        gate(repo)


def test_a_report_citing_an_unknown_entry_is_refused(repo: Path) -> None:
    dream(repo)
    report = repo / "memory/dream/2026-12-28.md"
    report.write_text(report.read_text() + "- journal:2026-01-01-invented\n")
    commit(repo)
    with pytest.raises(GateError, match=r"2026-12-28\.md cites ids that do not exist"):
        gate(repo)


def test_a_citation_already_in_a_bounded_file_is_not_checked_again(repo: Path) -> None:
    write(repo, {"MEMORY.md": "One, journal:2026-01-01-old.\n§\nTwo.\n"})
    git(repo, "switch", "-q", "main")
    git(repo, "merge", "-q", "dream")
    commit(repo, "old")
    git(repo, "switch", "-q", "dream")
    git(repo, "reset", "-q", "--hard", "main")
    dream(
        repo,
        [
            {
                "op": "add_entry",
                "file": "MEMORY.md",
                "text": "Three.",
                "reason": "r",
                "sources": [NOON_ID],
            }
        ],
    )
    assert gate(repo).day.isoformat() == "2026-12-28"


def test_the_gate_ignores_the_trama_toml_of_the_working_tree(repo: Path) -> None:
    dream(repo)
    (repo / "trama.toml").write_text("format = 2\n")
    args = ["--root", str(repo), "validate", "--expect", "dream"]
    result = CliRunner().invoke(main, [*args, "main", "dream"], obj=NOW)
    assert result.exit_code == 0, result.output


def test_closing_another_day_is_refused(repo: Path) -> None:
    dream(repo)
    (repo / f"{J}/27/0900-yesterday.md").unlink()
    commit(repo)
    with pytest.raises(GateError, match="only closes loose files of 2026-12-28"):
        gate(repo)


def test_a_round_without_a_report_or_with_a_rewritten_one_is_refused(repo: Path) -> None:
    write(repo, {"MEMORY.md": "One.\n"})
    commit(repo)
    with pytest.raises(GateError, match="writes 0"):
        gate(repo)
    dream(repo)
    git(repo, "switch", "-q", "main")
    git(repo, "merge", "-q", "--ff-only", "dream")
    git(repo, "switch", "-q", "dream")
    write(repo, {"memory/dream/2026-12-28.md": "another report\n"})
    commit(repo)
    with pytest.raises(GateError, match="only grows at the end"):
        gate(repo)


def test_removing_entry_files_without_appending_them_is_refused(repo: Path) -> None:
    dream(repo)
    write(repo, {DAY_28: "## Morning\n\nCoffee.\n"})
    commit(repo)
    with pytest.raises(GateError, match="removes the loose files and appends"):
        gate(repo)


def test_today_is_never_dreamed(repo: Path) -> None:
    dream(repo)
    with pytest.raises(GateError, match="has not ended"):
        check_dream(
            GitRepository(repo),
            "main",
            "dream",
            datetime.fromisoformat("2026-12-28T23:00-05:00"),
            parse(TRAMA_TOML),
        )


def test_a_report_with_a_header_of_another_day_is_refused(repo: Path) -> None:
    write(
        repo,
        {
            "memory/dream/2026-12-28.md": "<!-- dream day=2026-12-27 revision="
            + "a" * 40
            + " format=1 -->\n"
        },
    )
    commit(repo)
    with pytest.raises(GateError, match="header of the day 2026-12-28"):
        gate(repo)
