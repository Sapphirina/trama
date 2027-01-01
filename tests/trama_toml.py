"""The trama.toml of the tests."""

from pathlib import Path

TRAMA_TOML = """\
format = 1

[journal]
timezone = "America/New_York"
accept_days = 1
"""


def configure(root: Path) -> Path:
    """Give root the trama.toml of the tests."""
    (root / "trama.toml").write_text(TRAMA_TOML, encoding="utf-8")
    return root
