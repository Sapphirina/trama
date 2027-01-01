"""`trama memory status`: the size of the four L1 files and the bounded entries."""

import json
from pathlib import Path

import pytest
from click.testing import CliRunner

from trama.cli import main
from trama.config import ContextFile
from trama.memory.status import FileStatus, bounded_entries, render, status
from trama_toml import configure

CONTEXT = (
    ContextFile("AGENTS.md"),
    ContextFile("SOUL.md"),
    ContextFile("MEMORY.md", 2200),
    ContextFile("USER.md", 1375),
)


def write(root: Path, files: dict[str, str]) -> Path:
    for name, text in files.items():
        (root / name).write_text(text, encoding="utf-8")
    return root


def test_bounded_entries_split_on_a_line_with_only_the_separator() -> None:
    text = "One.\n§\nTwo, with § in the middle.\n§\n\n§\nThree.\n"
    assert bounded_entries(text) == ("One.", "Two, with § in the middle.", "Three.")


def test_status_of_the_four_files(tmp_path: Path) -> None:
    write(
        tmp_path,
        {"AGENTS.md": "# Agents\n", "MEMORY.md": "One.\n§\nLight.\n", "USER.md": "ç" * 1200},
    )
    found = status(tmp_path, CONTEXT)
    assert [item.name for item in found] == ["AGENTS.md", "SOUL.md", "MEMORY.md", "USER.md"]
    agents, soul, memory, user = found
    assert agents == FileStatus("AGENTS.md", exists=True, size=9)
    assert soul == FileStatus("SOUL.md", exists=False, size=0)
    assert memory == FileStatus(
        "MEMORY.md", exists=True, size=14, limit=2200, entries=("One.", "Light.")
    )
    # Characters, not bytes: 1,200 "ç" are 2,400 bytes in UTF-8.
    assert (user.size, user.used, user.crowded) == (1200, 1200 / 1375, True)


def test_render_numbers_the_entries_and_warns_above_80_percent(tmp_path: Path) -> None:
    write(tmp_path, {"MEMORY.md": "One.\n§\nLight.\n", "USER.md": "x" * 1200})
    assert render(status(tmp_path, CONTEXT)) == "\n".join(
        [
            "AGENTS.md: missing",
            "SOUL.md: missing",
            "MEMORY.md: 14 characters of 2200 (1%), 2 entries",
            "  [1] One.",
            "  [2] Light.",
            "USER.md: 1200 characters of 1375 (87%), 1 entries;"
            " above 80%, consolidate before adding",
            "  [1] " + "x" * 1200,
        ]
    )


def test_cli_status_as_json(tmp_path: Path) -> None:
    write(configure(tmp_path), {"SOUL.md": "I am an agent.\n", "MEMORY.md": "One.\n"})
    result = CliRunner().invoke(main, ["--root", str(tmp_path), "memory", "status", "--json"])
    # USER.md is missing: the report still comes out, and the exit code says so.
    assert result.exit_code == 1
    assert "USER.md missing" in result.stderr
    rows = {row["file"]: row for row in json.loads(result.stdout)}
    assert rows["SOUL.md"] == {
        "file": "SOUL.md",
        "exists": True,
        "size": 15,
        "limit": None,
        "used": None,
        "crowded": False,
        "entries": None,
    }
    assert rows["MEMORY.md"]["entries"] == ["One."]
    assert rows["USER.md"]["exists"] is False


@pytest.mark.parametrize(
    ("user", "problem"),
    [
        ("x" * 1376, "USER.md: 1376 characters, above the limit of 1375"),
        ("John Doe.\n§\n\n§\nShort.\n", "USER.md: 1 empty entries"),
    ],
)
def test_check_refuses_a_bounded_file_that_breaks_the_format(
    tmp_path: Path, user: str, problem: str
) -> None:
    root = write(configure(tmp_path), {"AGENTS.md": "", "SOUL.md": "", "MEMORY.md": ""})
    (root / "USER.md").write_text(user, encoding="utf-8")
    plain = CliRunner().invoke(main, ["--root", str(root), "memory", "status"])
    assert plain.exit_code == 0
    checked = CliRunner().invoke(main, ["--root", str(root), "memory", "status", "--check"])
    assert checked.exit_code == 1
    assert problem in checked.stderr


def test_check_accepts_the_empty_memory_of_a_newborn(tmp_path: Path) -> None:
    root = write(
        configure(tmp_path), dict.fromkeys(("AGENTS.md", "SOUL.md", "MEMORY.md", "USER.md"), "")
    )
    result = CliRunner().invoke(main, ["--root", str(root), "memory", "status", "--check"])
    assert result.exit_code == 0, result.output
