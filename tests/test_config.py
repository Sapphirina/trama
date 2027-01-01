"""trama.toml: the settings of one memory repository."""

from pathlib import Path

import pytest

from trama.config import ConfigError, ContextFile, DreamSettings, load, parse
from trama_toml import TRAMA_TOML, configure


def test_the_tests_trama_toml() -> None:
    config = parse(TRAMA_TOML)
    assert config.timezone.key == "America/New_York"
    assert config.policy.accept_days == 1
    assert [item.path for item in config.bounded] == ["MEMORY.md", "USER.md"]
    assert config.dream == DreamSettings()


def test_an_empty_trama_toml_is_utc_today_only_and_the_four_context_files() -> None:
    config = parse("")
    assert (config.timezone.key, config.policy.accept_days) == ("UTC", 1)
    assert [(item.path, item.limit) for item in config.context] == [
        ("AGENTS.md", None),
        ("SOUL.md", None),
        ("MEMORY.md", 2200),
        ("USER.md", 1375),
    ]


def test_the_dream_table() -> None:
    config = parse('[dream]\nmodel = "x/y"\nprompt = "dream.md"\nbacklog_alarm = 5\n')
    assert config.dream == DreamSettings(model="x/y", prompt="dream.md", backlog_alarm=5)
    assert parse('[dream]\nreasoning_effort = "medium"\n').dream.reasoning_effort == "medium"


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("format = 2", "format 2"),
        ("[journal]\ntimezone = 'Moon/Base'", "unknown time zone"),
        ("[journal]\naccept_days = -1", "accept_days"),
        ("[dream]\nmodel = 3", "dream.model"),
        ("[dream]\nreasoning_effort = 'average'", "reasoning_effort"),
        ("journal = 1", r"\[journal\]"),
        ("not toml", "invalid"),
    ],
)
def test_settings_the_engine_cannot_use_are_refused(text: str, message: str) -> None:
    with pytest.raises(ConfigError, match=message):
        parse(text)


def test_load_reads_the_root(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match=r"no trama\.toml"):
        load(tmp_path)
    assert load(configure(tmp_path)).context[0] == ContextFile("AGENTS.md")
