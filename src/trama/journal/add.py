"""Write a new Journal entry in the working tree, already in the format the check accepts."""

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from trama.config import DESCRIPTIONS, Policy
from trama.journal.entries import (
    Entry,
    EntryError,
    Header,
    Title,
    check_new,
    entries,
    entry_path,
    render,
)
from trama.journal.layout import JOURNAL
from trama.paths import inside


def read_journal(root: Path) -> dict[str, str]:
    """The Journal files of a working tree, by repository path, without README.md and TEMPLATE.md.

    A root without memory/journal is an error, so that a wrong --root never reads as an
    empty Journal.
    """
    directory = inside(root, JOURNAL)
    if not directory.is_dir():
        raise EntryError(f"no Journal in {directory}: check --root")
    return {
        path.relative_to(root).as_posix(): path.read_text(encoding="utf-8")
        for path in sorted(directory.rglob("*.md"))
        if path.is_file() and not path.is_symlink() and path.name not in DESCRIPTIONS
    }


@dataclass(frozen=True, slots=True)
class NewEntry:
    """What `trama journal add` was asked to record."""

    title: str
    body: str
    at: datetime
    by: str
    key: str | None = None
    fixes: str | None = None


def local_minute(at: datetime, timezone: ZoneInfo) -> datetime:
    """The time at, in the Journal's time zone, to the minute. A naive time is already local."""
    moment = at if at.tzinfo is not None else at.replace(tzinfo=timezone)
    return moment.astimezone(timezone).replace(second=0, microsecond=0)


def add(root: Path, new: NewEntry, now: datetime, policy: Policy) -> Entry:
    """Write the entry file under root and return it; nothing is written if it is invalid."""
    at = local_minute(new.at, policy.timezone)
    clock = at.strftime("%H:%M")
    title = Title(new.title.strip(), clock)
    path = entry_path(at.date(), title)
    identifier = Path(path).stem
    header = Header(f"{at.date().isoformat()}-{identifier}", at, new.by, new.key, new.fixes)
    if not new.body.strip():
        raise EntryError("the entry needs text")
    text = render(f"{title.text} · {clock}", header, new.body)
    target = inside(root, path)
    if target.exists():
        raise EntryError(f"the file already exists: {path}")
    entry = check_new(path, text, entries(read_journal(root)), now, policy)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("x", encoding="utf-8") as file:
        file.write(text)
    return entry
