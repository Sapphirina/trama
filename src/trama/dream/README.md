# Dream

The dream is the nightly run that learns from the Journal. It reads the entries it has not read yet, maintains the KnowledgeDB and the bounded context files (for example, `MEMORY.md` and `USER.md`) and closes those entries into their day file, all in the same commit. The full contract is in [`SPEC.md`](../../../SPEC.md), section *The dream*.

## The state is the layout

A loose file in `memory/journal/YYYY/MM/DD/` is an entry the dream has not read yet. So a day is **pending** when it is before today and still has loose files. There is no cursor, SHA or list of read entries to keep:

- **A run that fails** writes nothing, and the day stays pending.
- **A night that does not run** leaves two days pending, and the next run handles both, one at a time, oldest first.
- **A late entry,** one that arrives after its day was closed, stays loose and goes into the next run. The dream closes only the files it read.

## A run

1. **`prepare`** reads the working tree of a checkout, names its `HEAD` as the revision and builds the day's context as JSON:
   - the loose entries, to learn from;
   - the already closed entries of the same day and the ones they correct (`fixes`), as context;
   - the context files, with the entries of the bounded ones numbered;
   - all the notes;
   - the prompt from `trama.toml`.
2. **The model answers** with operations:
   - `write_note` and `retire_note` for the KnowledgeDB;
   - `add_entry`, `replace_entry` and `remove_entry` for the bounded files.

   Each operation has a reason and sources by id. The model never writes files.
3. **`apply`** checks the answer, refuses it whole if a rule breaks, applies it, closes the files it read and writes the report to `memory/dream/YYYY-MM-DD.md`. The report is written by the code, from the operations.

`run` does the three steps, calling the model in the `[dream]` section of `trama.toml` through an OpenAI-compatible API (OpenRouter, for example). If the answer is refused, it asks once more, with the list of problems. Without an API key, an agent (Claude Code or OpenCode) can read the `prepare` output, write the answer and hand it to `apply`.

## Commands

```console
$ trama dream pending
{"days": ["2026-12-28"], "alarm": false}

$ trama dream prepare > run.json               # the oldest pending day
$ trama dream apply run.json answer.json       # or "-" to read the answer from standard input
$ trama dream run                              # the three steps, with the model from trama.toml
$ trama dream run --day 2026-12-28 --again     # dream again a day already closed
```

- **`pending`** lists the pending days. `alarm` turns on when the queue reaches `dream.backlog_alarm` days.
- **`prepare`**, **`apply`** and **`run`** refuse today, which is still being written.
- **`apply`** refuses a context that does not have the shape of what `prepare` prints: another `format`, a field that is missing or has another type, or context files other than the format's four, with their limits.
- **`apply`** also refuses if the checkout changed since `prepare`, that is, if an entry disappeared or changed its text, a KnowledgeDB note changed or a bounded file changed. It also refuses an answer whose `summary`, `reason` or text cites a `journal:<id>` that does not exist.

## The gate and the workflow

- **The gate** is `trama validate --expect dream BASE HEAD` (in `src/trama/validate.py`): it checks the run's commit against the `trama.toml` of `BASE`, running the trama and the lock of `BASE`, never those of the run.
- **The dream prompt and the workflow** that runs the dream, checks it and pushes live in the memory repository. For example, a prompt file and a workflow under `.github/workflows/`.
