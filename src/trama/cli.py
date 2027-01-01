"""The `trama` command: reads the arguments and calls the package. No logic lives here.

Output for machines is JSON on one line; `journal show`, and `memory status` and
`memory search` without --json, are text for reading. Every refusal is a message on
stderr and exit code 1.
"""

import json
import os
import subprocess
from collections.abc import Callable
from dataclasses import asdict
from datetime import date, datetime
from functools import cached_property, wraps
from pathlib import Path
from typing import TextIO
from zoneinfo import ZoneInfo

import click

from trama.config import CONFIG, Config, load
from trama.config import parse as parse_config
from trama.dream.answer import extract, parse
from trama.dream.apply import Applied, apply
from trama.dream.context import (
    Round,
    backlog_alarm,
    pending,
    prepare,
    read_round,
    round_day,
)
from trama.dream.model import OpenAICompatible
from trama.dream.run import run
from trama.git import GitRepository
from trama.journal.add import NewEntry, add, local_minute, read_journal
from trama.journal.check import check
from trama.journal.entries import Entry, entries
from trama.journal.query import between, by_ids
from trama.memory.index import rebuild
from trama.memory.recall import level_of, recall
from trama.memory.status import missing_bounded, render, status
from trama.validate import check_dream


class Settings:
    """The repository root, its trama.toml and the current time, read when first used.

    A command that reads the memory repository needs its trama.toml, so that a wrong --root
    is an error and never an empty memory. The commands that run on the server's host, which
    has no repository, never touch them.
    """

    def __init__(self, root: Path, clock: datetime | None) -> None:
        self._root = root
        self._clock = clock

    @cached_property
    def config(self) -> Config:
        """The trama.toml of the root, read on first use."""
        return load(self._root)

    @property
    def root_path(self) -> Path:
        """The root as given, for the gate, which reads only git objects."""
        return self._root

    @property
    def root(self) -> Path:
        """The repository root, once it is known to hold a trama.toml."""
        self.config  # noqa: B018 - a repository root is one with a trama.toml.
        return self._root

    @cached_property
    def now(self) -> datetime:
        """The current time, or the one a test fixed, in the Journal's time zone."""
        return self.now_in(self.config.timezone)

    def now_in(self, timezone: ZoneInfo) -> datetime:
        """The current time in timezone, without reading the working tree's trama.toml."""
        return local_minute(self._clock, timezone) if self._clock else datetime.now(timezone)


def _refusals[**P](command: Callable[P, None]) -> Callable[P, None]:
    """Turn a refused entry or a failed git call into a message and exit code 1."""

    @wraps(command)
    def run(*args: P.args, **kwargs: P.kwargs) -> None:
        try:
            command(*args, **kwargs)
        except ValueError as error:
            raise click.ClickException(str(error)) from error
        except subprocess.CalledProcessError as error:
            raise click.ClickException(error.stderr.decode().strip()) from error

    return run


def _iso_datetime(_: click.Context, __: click.Parameter, value: str | None) -> datetime | None:
    """Read an ISO 8601 date and time, with or without a time zone."""
    if value is None:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        raise click.BadParameter(f"use YYYY-MM-DDTHH:MM, not {value!r}") from None


def _iso_date(_: click.Context, __: click.Parameter, value: str | None) -> date | None:
    """Read an ISO 8601 date, YYYY-MM-DD."""
    if value is None:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise click.BadParameter(f"use YYYY-MM-DD, not {value!r}") from None


def _iso_dates(
    context: click.Context, parameter: click.Parameter, values: tuple[str, ...]
) -> tuple[date, ...]:
    """Read repeated ISO 8601 dates."""
    return tuple(day for value in values if (day := _iso_date(context, parameter, value)))


def _emit(data: object) -> None:
    click.echo(json.dumps(data, ensure_ascii=False))


def _summary(entry: Entry) -> dict[str, str]:
    return {"id": entry.id, "path": entry.path}


def _row(entry: Entry) -> dict[str, str | None]:
    header = entry.header
    return {
        "id": entry.id,
        "day": entry.day.isoformat(),
        "time": entry.title.clock,
        "title": entry.title.text,
        "path": entry.path,
        "by": header.by if header else None,
        "key": header.key if header else None,
        "fixes": header.fixes if header else None,
    }


@click.group()
@click.option(
    "--root",
    type=click.Path(exists=True, file_okay=False, path_type=Path),
    default=Path(),
    help="Root of the repository (default: the current directory).",
)
@click.pass_context
def main(context: click.Context, root: Path) -> None:
    """An agent's memory: the Journal, the dream, the index and search."""
    # Tests fix the clock by passing a datetime as click's obj; the command line cannot,
    # so no argument moves the gate's window or the date of a new entry.
    clock = context.obj if isinstance(context.obj, datetime) else None
    context.obj = Settings(root, clock)


@main.group()
def journal() -> None:
    """The Journal."""


@journal.command(name="add")
@click.argument("title")
@click.option(
    "--at",
    callback=_iso_datetime,
    metavar="YYYY-MM-DDTHH:MM",
    help="Date and time, within trama.toml's window (default: now, in the Journal's time zone).",
)
@click.option("--by", default="session", show_default=True, help="Who writes.")
@click.option("--key", help="Key of the occurrence, so it is not recorded twice.")
@click.option("--fixes", metavar="ID", help="Id of the entry this one corrects.")
@click.option(
    "--text",
    type=click.File(encoding="utf-8"),
    default="-",
    help="File with the text (default: standard input).",
)
@click.pass_obj
@_refusals
def add_entry(  # noqa: PLR0913, PLR0917 - click passes one argument per option.
    settings: Settings,
    title: str,
    at: datetime | None,
    by: str,
    key: str | None,
    fixes: str | None,
    text: TextIO,
) -> None:
    """Write a new entry with TITLE, without the time."""
    moment = local_minute(at or settings.now, settings.config.timezone)
    new = NewEntry(title, text.read(), moment, by, key, fixes)
    _emit(_summary(add(settings.root, new, settings.now, settings.config.policy)))


@journal.command(name="list")
@click.option("--from", "first", callback=_iso_date, metavar="YYYY-MM-DD", help="From this day on.")
@click.option("--day", "only", callback=_iso_date, metavar="YYYY-MM-DD", help="Only this day.")
@click.pass_obj
@_refusals
def list_entries(settings: Settings, first: date | None, only: date | None) -> None:
    """List the entries as JSON, by day and time."""
    if first is not None and only is not None:
        raise click.UsageError("use --from or --day, not both")
    found = between(entries(read_journal(settings.root)), first=first, only=only)
    _emit([_row(entry) for entry in found])


@journal.command(name="show")
@click.argument("ids", metavar="ID...", nargs=-1, required=True)
@click.pass_obj
@_refusals
def show_entry(settings: Settings, ids: tuple[str, ...]) -> None:
    """Show the entries with the IDs, in the order asked, each with its id and path."""
    found = by_ids(entries(read_journal(settings.root)), ids)
    click.echo("\n\n".join(f"==> {e.id} · {e.path} <==\n{e.text}" for e in found))


@main.group()
def memory() -> None:
    """The context files and search."""


@memory.command(name="status")
@click.option("--json", "as_json", is_flag=True, help="Output as JSON.")
@click.option("--check", is_flag=True, help="Exit with code 1 if a bounded file breaks the format.")
@click.pass_obj
@_refusals
def memory_status(settings: Settings, *, as_json: bool, check: bool) -> None:
    """The size of the context files and the numbered entries of the bounded ones.

    With --check, refuse a bounded file over its limit or with an empty entry.
    """
    found = status(settings.root, settings.config.context)
    if as_json:
        _emit(
            [
                {
                    "file": item.name,
                    "exists": item.exists,
                    "size": item.size,
                    "limit": item.limit,
                    "used": round(item.used, 3) if item.used is not None else None,
                    "crowded": item.crowded,
                    "entries": list(item.entries) if item.limit is not None else None,
                }
                for item in found
            ]
        )
    else:
        click.echo(render(found))
    missing = missing_bounded(found)
    if missing:
        raise click.ClickException(f"{', '.join(missing)} missing in {settings.root}")
    problems = [problem for item in found for problem in item.problems]
    if check and problems:
        raise click.ClickException("; ".join(problems))


@memory.command(name="search")
@click.argument("text")
@click.option("-l2", "knowledge", is_flag=True, help="Search the KnowledgeDB.")
@click.option("-l3", "journal", is_flag=True, help="Search the Journal.")
@click.option(
    "--day",
    "days",
    multiple=True,
    callback=_iso_dates,
    metavar="YYYY-MM-DD",
    help="Only the Journal entries of this day; repeat for more than one.",
)
@click.option("--json", "as_json", is_flag=True, help="Output as JSON.")
@click.pass_obj
@_refusals
def memory_search(  # noqa: PLR0913 - click passes one argument per option.
    settings: Settings,
    *,
    text: str,
    knowledge: bool,
    journal: bool,
    days: tuple[date, ...],
    as_json: bool,
) -> None:
    """Excerpts of the KnowledgeDB and the Journal that answer TEXT, each with its lines.

    Without -l2 or -l3, search both.
    """
    level = level_of(knowledge=knowledge, journal=journal)
    found = recall(settings.root, text, level=level, days=days)
    if as_json:
        _emit(
            {
                "backend": found.backend,
                "revision": found.revision,
                "hits": [asdict(hit) for hit in found.hits],
            }
        )
        return
    if not found.hits:
        click.echo("no evidence")
    for hit in found.hits:
        click.echo(f"{hit.id} · {hit.level} · {hit.path}:{hit.first}-{hit.last}\n{hit.text}\n")


@main.group()
def index() -> None:
    """The memory's FTS5 index, rebuilt from the files."""


@index.command(name="build")
@click.pass_obj
@_refusals
def index_build(settings: Settings) -> None:
    """Rebuild the index in .local/memory.sqlite from the KnowledgeDB and the Journal."""
    _emit(rebuild(settings.root))


@index.command(name="publish")
@click.argument("archive", type=click.Path(path_type=Path))
@click.argument("commit")
@click.argument("day", callback=_iso_date)
@click.argument("revision")
@click.argument("digest")
@_refusals
def index_publish(archive: Path, commit: str, day: date, revision: str, digest: str) -> None:
    """On the server's host: index the memory package ARCHIVE and make it the active snapshot."""
    from trama.server.snapshot import Package, publish_upload

    _emit(publish_upload(Package(archive, commit, day, revision, digest)))


@main.command(name="server")
@_refusals
def server() -> None:
    """On the server's host: serve the active snapshot over MCP, behind the GitHub login."""
    # The server's dependencies are the server extra's (trama[server]).
    from trama.server.app import serve

    serve()


@main.group()
def dream() -> None:
    """The dream: learn from the loose entries and close their day."""


def _round(settings: Settings, day: date | None, *, again: bool) -> Round:
    if day is None and again:
        raise click.UsageError("--again needs --day")
    chosen = round_day(lambda: entries(read_journal(settings.root)), settings.now.date(), day)
    return prepare(settings.root, settings.config, chosen, again=again)


def _applied(applied: Applied) -> dict[str, object]:
    return {
        "day": applied.day,
        "closed": list(applied.closed),
        "written": list(applied.written),
        "removed": list(applied.removed),
        "report": applied.report,
    }


_DAY = click.option(
    "--day",
    callback=_iso_date,
    metavar="YYYY-MM-DD",
    help="The day (default: the oldest pending one).",
)
_AGAIN = click.option("--again", is_flag=True, help="Dream again a day already closed.")


@dream.command(name="pending")
@click.pass_obj
@_refusals
def dream_pending(settings: Settings) -> None:
    """The days before today that still have loose entries, oldest first."""
    days = pending(entries(read_journal(settings.root)), settings.now.date())
    alarm = backlog_alarm(days, settings.config.dream)
    _emit({"days": [day.isoformat() for day in days], "alarm": alarm})
    if alarm:
        click.echo(f"{len(days)} days wait for the dream", err=True)


@dream.command(name="prepare")
@_DAY
@_AGAIN
@click.pass_obj
@_refusals
def dream_prepare(settings: Settings, *, day: date | None, again: bool) -> None:
    """The context of one round as JSON, for a model or an agent to answer."""
    _emit(_round(settings, day, again=again).data)


@dream.command(name="apply")
@click.argument("context", type=click.File(encoding="utf-8"))
@click.argument("answer", type=click.File(encoding="utf-8"))
@click.pass_obj
@_refusals
def dream_apply(settings: Settings, context: TextIO, answer: TextIO) -> None:
    """Check the answer ANSWER to the context CONTEXT of prepare, and apply it."""
    round = read_round(json.load(context))
    ids = {entry.id for entry in entries(read_journal(settings.root))}
    _emit(_applied(apply(settings.root, round, parse(extract(answer.read()), round, ids))))


@dream.command(name="run")
@_DAY
@_AGAIN
@click.pass_obj
@_refusals
def dream_run(settings: Settings, *, day: date | None, again: bool) -> None:
    """Prepare, ask the model of trama.toml and apply one round."""
    round = _round(settings, day, again=again)
    model = OpenAICompatible.from_settings(settings.config.dream, os.environ)
    _emit(_applied(run(settings.root, round, model)))


@main.command(name="validate")
@click.option(
    "--expect",
    type=click.Choice(["entry", "dream"]),
    required=True,
    help="The kind of write HEAD must be.",
)
@click.argument("base")
@click.argument("head")
@click.pass_obj
@_refusals
def validate(settings: Settings, expect: str, base: str, head: str) -> None:
    """Check that HEAD is the expected write on top of BASE (the current main).

    Reads only git objects, with the trama.toml of BASE: the change does not loosen the rules
    it is checked by. Run the trama and the lock of BASE, never those of HEAD.
    """
    repository = GitRepository(settings.root_path)
    base, head = repository.commit(base), repository.commit(head)
    text = repository.read(base, CONFIG)
    config = parse_config(text)
    now = settings.now_in(config.timezone)
    if expect == "entry":
        entry = check(repository, base, head, now, config.policy)
        _emit({"kind": "entry", **_summary(entry)})
        return
    round = check_dream(repository, base, head, now, config)
    _emit({"kind": "dream", "day": round.day.isoformat(), "closed": list(round.closed)})
