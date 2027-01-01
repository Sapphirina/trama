"""python -m trama runs the CLI."""

import subprocess
import sys


def test_python_m_runs_the_cli() -> None:
    result = subprocess.run(
        [sys.executable, "-B", "-m", "trama", "--help"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert result.stdout.startswith("Usage: trama ")
    assert "journal" in result.stdout
