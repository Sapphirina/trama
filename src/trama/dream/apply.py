"""Apply an answer to the working tree: the notes, the bounded files, the day and the report.

Everything is computed first and written last, so a refused answer writes nothing. The
working tree must still be the one the round was prepared from.
"""

from dataclasses import dataclass
from pathlib import Path

from trama.config import FORMAT
from trama.dream.answer import Answer, Operation, edit_bounded
from trama.dream.context import DreamError, Round
from trama.journal.add import read_journal
from trama.journal.compaction import close
from trama.journal.entries import entries
from trama.knowledge import KNOWLEDGE, read_notes
from trama.memory.status import bounded_entries, bounded_text
from trama.paths import inside

DREAMS = Path("memory/dream")


@dataclass(frozen=True, slots=True)
class Applied:
    """What a round changed, by repository path."""

    day: str
    closed: tuple[str, ...]
    written: tuple[str, ...]
    removed: tuple[str, ...]
    report: str


def _sources(op: Operation) -> str:
    return ", ".join(f"journal:{source}" for source in op.sources)


def _change(op: Operation) -> str:
    if op.id is not None:
        target = f"`{op.id}`"
    elif op.number is not None:
        target = f"{op.file} [{op.number}]"
    else:
        target = f"{op.file} [after {op.after}]" if op.after is not None else f"{op.file}"
    return f"- {op.op} {target}: {op.reason} ({_sources(op)})"


def render_report(round: Round, answer: Answer) -> str:
    """The report block of one round, written by the engine from the answer."""
    read = [f"- journal:{item['id']}" for item in round.data["entries"]]
    changes = [_change(op) for op in answer.operations] or ["- none"]
    header = (
        f"<!-- dream day={round.data['day']} revision={round.data['revision']} format={FORMAT} -->"
    )
    return "\n".join(
        [header, "", answer.summary, "", "## Read", *read, "", "## Changes", *changes, ""]
    )


def _same_as_prepared(
    root: Path, round: Round, files: dict[str, str], notes: dict[str, str]
) -> None:
    """Refuse a tree whose entries, notes or bounded files differ from what the model read.

    Otherwise apply would close text the model never read, or overwrite a note edited
    since prepare with a text written from its older version.
    """
    now = {entry.id: entry for entry in entries(files)}
    for item in round.data["entries"]:
        found = now.get(item["id"])
        if found is None or found.text != item["text"] or found.path != item["path"]:
            raise DreamError(f"entry {item['id']} changed since prepare: {item['path']}")
    if notes != {note["id"]: note["text"] for note in round.data["notes"]}:
        raise DreamError("the KnowledgeDB changed since prepare")
    for row in round.bounded:
        path = inside(root, row["path"])
        now = bounded_entries(path.read_text(encoding="utf-8")) if path.is_file() else ()
        if list(now) != row["entries"]:
            raise DreamError(f"{row['path']} changed since prepare")


def _note_changes(answer: Answer, notes: dict[str, str]) -> tuple[dict[str, str], list[str]]:
    """The note files to write and to remove."""
    writes: dict[str, str] = {}
    removes: list[str] = []
    for op in answer.operations:
        path = (KNOWLEDGE / f"{op.id}.md").as_posix()
        if op.op == "write_note" and op.text is not None:
            writes[path] = op.text
        elif op.op == "retire_note":
            if op.id not in notes:
                raise DreamError(f"note {op.id} no longer exists")
            removes.append(path)
    return writes, removes


def _bounded_changes(round: Round, answer: Answer) -> dict[str, str]:
    """The new text of each bounded file the answer changes."""
    writes: dict[str, str] = {}
    for row in round.bounded:
        mine = [op for op in answer.operations if op.file == row["path"]]
        if mine:
            writes[row["path"]] = bounded_text(edit_bounded(row["entries"], mine))
    return writes


def _report(root: Path, round: Round, answer: Answer) -> tuple[str, str]:
    """The report's path and its text with this round's block at the end."""
    report = (DREAMS / f"{round.data['day']}.md").as_posix()
    block = render_report(round, answer)
    path = inside(root, report)
    previous = path.read_text(encoding="utf-8") if path.is_file() else ""
    return report, f"{previous}\n{block}" if previous else block


def _write(root: Path, writes: dict[str, str], removes: list[str], closing: list[str]) -> None:
    """Write and remove the files, then remove the day folders the closing emptied.

    Every path is checked before the first write, so a path through a symbolic link
    writes nothing.
    """
    targets = {path: inside(root, path) for path in writes}
    gone = [inside(root, path) for path in removes]
    for path, text in writes.items():
        target = targets[path]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    for target in gone:
        target.unlink()
    for path in closing:
        folder = inside(root, path).parent
        if folder.is_dir() and not any(folder.iterdir()):
            folder.rmdir()


def apply(root: Path, round: Round, answer: Answer) -> Applied:
    """Write the round's changes under root and return what changed.

    Raises:
        DreamError: the Journal, the notes or a context file changed since the prepare;
            nothing is written then.
    """
    files = read_journal(root)
    notes = read_notes(root)
    _same_as_prepared(root, round, files, notes)
    writes, removes = _note_changes(answer, notes)
    writes |= _bounded_changes(round, answer)
    closing = round.closing
    after = close(files, closing)
    removes += closing
    writes |= {path: text for path, text in after.items() if files.get(path) != text}
    report, text = _report(root, round, answer)
    writes[report] = text
    _write(root, writes, removes, closing)
    closed = tuple(item["id"] for item in round.data["entries"] if item["closes"])
    return Applied(round.data["day"], closed, tuple(sorted(writes)), tuple(sorted(removes)), report)
