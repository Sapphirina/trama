"""The settings of one memory repository, read from trama.toml at its root.

The engine knows the format (where the Journal, the KnowledgeDB and the dream reports
live, how an entry is written, and the four context files with their limits); trama.toml
says what belongs to one agent: its time zone, how far back a new entry may be dated, and
how the dream reaches a model.
"""

import ipaddress
import tomllib
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from trama.paths import inside

CONFIG = "trama.toml"
FORMAT = 1


class ConfigError(ValueError):
    """trama.toml is missing, unreadable or says something the engine cannot use."""


@dataclass(frozen=True, slots=True)
class Policy:
    """What a new Journal entry must respect besides its format.

    accept_days is how many days before today an entry may still be dated: 1 accepts
    today and yesterday, for a routine that starts before midnight and ends after it.
    """

    timezone: ZoneInfo
    accept_days: int = 1


@dataclass(frozen=True, slots=True)
class ContextFile:
    """A file loaded at every wake-up.

    With a limit, it is bounded memory: short entries separated by a line holding only
    "§", within limit characters counted with len().
    """

    path: str
    limit: int | None = None


# The context files are part of the format, not a setting: every memory wakes up with these
# four, in this order, and only the two bounded ones change in a dream round.
CONTEXT = (
    ContextFile("AGENTS.md"),
    ContextFile("SOUL.md"),
    ContextFile("MEMORY.md", 2200),
    ContextFile("USER.md", 1375),
)


# Files that describe a collection (the Journal, the KnowledgeDB) and are not part of it.
DESCRIPTIONS = frozenset({"README.md", "TEMPLATE.md"})


# The values of the chat completions API's reasoning_effort, for the models that reason.
REASONING_EFFORTS = ("none", "minimal", "low", "medium", "high", "xhigh")


@dataclass(frozen=True, slots=True)
class DreamSettings:
    """How the dream reaches a model through an OpenAI-compatible chat completions API."""

    model: str | None = None
    base_url: str = "https://openrouter.ai/api/v1"
    api_key_env: str = "OPENROUTER_API_KEY"
    prompt: str | None = None
    backlog_alarm: int = 3
    reasoning_effort: str | None = None


@dataclass(frozen=True, slots=True)
class Config:
    """What a memory repository's trama.toml sets: the Journal policy and the dream."""

    policy: Policy
    dream: DreamSettings = field(default_factory=DreamSettings)

    @property
    def context(self) -> tuple[ContextFile, ...]:
        """The context files, fixed by the format."""
        return CONTEXT

    @property
    def timezone(self) -> ZoneInfo:
        """The Journal's time zone."""
        return self.policy.timezone

    @property
    def bounded(self) -> tuple[ContextFile, ...]:
        """The context files with a limit, in the order of the format."""
        return tuple(item for item in self.context if item.limit is not None)


def _table(data: dict[str, Any], name: str) -> dict[str, Any]:
    value = data.get(name, {})
    if not isinstance(value, dict):
        raise ConfigError(f"[{name}] must be a table")
    return value


def _int(data: dict[str, Any], name: str, default: int, *, minimum: int) -> int:
    value = data.get(name, default)
    if not isinstance(value, int) or isinstance(value, bool) or value < minimum:
        raise ConfigError(f"{name} must be an integer of at least {minimum}")
    return value


def _is_loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _check_base_url(value: str) -> None:
    """The model's key and the whole memory travel to base_url: HTTPS only, but on loopback."""
    url = urlsplit(value)
    host = url.hostname or ""
    if not host or url.scheme not in ("https", "http") or url.username or url.password:
        raise ConfigError(f"dream.base_url must be an https:// URL: {value!r}")
    if url.scheme == "http" and not _is_loopback(host):
        raise ConfigError(f"dream.base_url must use https unless it is on loopback: {value!r}")


def _check_prompt(value: str) -> None:
    """The prompt is a file of the repository: a relative path that does not go up."""
    path = PurePosixPath(value)
    if not value or path.is_absolute() or Path(value).is_absolute() or ".." in path.parts:
        raise ConfigError(f"dream.prompt must be a relative path inside the repository: {value!r}")


def _dream(data: dict[str, Any]) -> DreamSettings:
    table = _table(data, "dream")
    defaults = DreamSettings()
    text = {}
    for name in ("model", "base_url", "api_key_env", "prompt"):
        value = table.get(name, getattr(defaults, name))
        if value is not None and not isinstance(value, str):
            raise ConfigError(f"dream.{name} must be a string")
        text[name] = value
    _check_base_url(text["base_url"])
    if text["prompt"] is not None:
        _check_prompt(text["prompt"])
    alarm = _int(table, "backlog_alarm", defaults.backlog_alarm, minimum=1)
    effort = table.get("reasoning_effort")
    if effort is not None and effort not in REASONING_EFFORTS:
        raise ConfigError(f"dream.reasoning_effort must be one of {', '.join(REASONING_EFFORTS)}")
    return DreamSettings(**text, backlog_alarm=alarm, reasoning_effort=effort)


def parse(text: str) -> Config:
    """The settings in the text of a trama.toml."""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise ConfigError(f"invalid {CONFIG}: {error}") from error
    if data.get("format", FORMAT) != FORMAT:
        raise ConfigError(
            f"{CONFIG} is in format {data['format']}; this trama reads format {FORMAT}"
        )
    journal = _table(data, "journal")
    name = journal.get("timezone", "UTC")
    try:
        timezone = ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, TypeError) as error:
        raise ConfigError(f"unknown time zone in journal.timezone: {name!r}") from error
    policy = Policy(timezone, _int(journal, "accept_days", 1, minimum=0))
    return Config(policy, _dream(data))


def load(root: Path) -> Config:
    """The settings of the repository at root.

    Raises:
        ConfigError: root holds no trama.toml, or it breaks the format.
        PathError: trama.toml is a symbolic link.
    """
    path = inside(root, CONFIG)
    if not path.is_file():
        raise ConfigError(f"no {CONFIG} in {root}: check --root")
    return parse(path.read_text(encoding="utf-8"))
