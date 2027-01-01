"""One dream round end to end: prepare, ask the model, check the answer and apply it."""

import json
from pathlib import Path

from trama.config import FORMAT
from trama.dream.answer import Answer, AnswerError, extract, parse
from trama.dream.apply import Applied, apply
from trama.dream.context import Round
from trama.dream.model import Model
from trama.journal.add import read_journal
from trama.journal.entries import entries

ENGINE = f"""\
You are the dream of an agent's memory. Learn from the Journal entries in "entries" and
keep the KnowledgeDB notes and the bounded context files true, following the agent's own
instructions in "prompt". "dreamed" and "corrected" are context: entries of the same day
already learned from, and older entries that today's entries correct.

Answer with one JSON object and nothing else:
{{"format": {FORMAT}, "day": "<the day of the context>", "summary": "<what you learned>",
 "operations": [...]}}

Each operation has "reason" (why) and "sources" (a non-empty list of entry ids):
- {{"op": "write_note", "id": "<note id>", "text": "<the whole Markdown note>", ...}}
  creates or replaces a note. Its text cites the Journal as journal:<entry id>.
- {{"op": "retire_note", "id": "<note id>", ...}} removes a note that no longer holds.
- {{"op": "add_entry", "file": "<bounded file>", "text": "...", "after": <n>, ...}}
  ("after" is optional: the default is the end, 0 is first)
- {{"op": "replace_entry", "file": "<bounded file>", "number": <n>, "text": "...", ...}}
- {{"op": "remove_entry", "file": "<bounded file>", "number": <n>, ...}}
Numbers refer to the entries of a bounded file as listed in "context", from 1. Change an
entry or a note at most once. Every bounded file must end within its "limit" characters.
When nothing durable was learned, answer with an empty "operations" list.
"""


def _journal_ids(root: Path) -> set[str]:
    return {entry.id for entry in entries(read_journal(root))}


def ask(model: Model, round: Round, journal_ids: set[str]) -> Answer:
    """The model's answer to round, asking once more with the problems if it is refused."""
    user = json.dumps(round.data, ensure_ascii=False)
    raw = model.complete(ENGINE, user)
    try:
        return parse(extract(raw), round, journal_ids)
    except AnswerError as error:
        retry = (
            f"{user}\n\nYour previous answer was refused for these problems; answer again "
            "with all of them fixed:\n- " + "\n- ".join(error.problems)
        )
        return parse(extract(model.complete(ENGINE, retry)), round, journal_ids)


def run(root: Path, round: Round, model: Model) -> Applied:
    """Ask model about round and apply the answer under root."""
    ids = _journal_ids(root)
    answer = ask(model, round, ids)
    return apply(root, round, answer)
