# Domain

The long-term memory of an AI agent, kept in a git repository as Markdown: **a log and what is derived from it**. The Journal (L3) is the log, append-only. The dream is a projection made by a model: it reads the entries not yet dreamed, maintains the KnowledgeDB (L2) and the bounded context files (L1) and closes the entries into the day file. The index and the published snapshot are deterministic projections that serve recall only. The full contract is in [`SPEC.md`](../SPEC.md); the terms, in [`GLOSSARY.md`](GLOSSARY.md).

## Models

### Configuration (`Config`)

- **What:** the `trama.toml` of a memory repository: what belongs to one agent.
- **Attributes that matter:** `policy.timezone`, `policy.accept_days`, `dream` (`DreamSettings`). `format` must be `FORMAT`.
- **Relations:** `Config.context` returns `CONTEXT`, which belongs to the format, not to `trama.toml`.
- **Where:** `src/trama/config.py`: `Config`, `Policy`, `DreamSettings`, `parse`, `load`.

### Context file (`ContextFile`)

- **What:** one of the four files loaded on every wake-up (L1).
- **Attributes that matter:** `path`, `limit`. With a `limit`, it is a bounded file: short entries separated by a line holding only `§`, counted with `len()`.
- **Relations:** the dream changes only the bounded ones, through the `add_entry`, `replace_entry` and `remove_entry` operations.
- **Where:** `src/trama/config.py`: `ContextFile`, `CONTEXT`; `src/trama/memory/status.py`: `bounded_entries`, `bounded_text`, `FileStatus`.

### Entry (`Entry`)

- **What:** a Journal record, as it was written.
- **Attributes that matter:** `id` (stable), `day`, `title` (`Title`), `header` (`Header`: `at`, `by`, `key`, `fixes`), `path` (the file it is in now), `text`.
- **Relations:** `header.fixes` points to another `Entry`. Notes, reports and operations cite it as `journal:<id>`. It lives in an entry file or in a day file (`JournalFile`).
- **Where:** `src/trama/journal/entries.py`: `Entry`, `Header`, `Title`, `entries`, `check_new`; `src/trama/journal/layout.py`: `JournalFile`, `JournalEntry`.

### KnowledgeDB note (no type; `dict[str, str]`)

- **What:** durable knowledge, one Markdown note per subject (L2).
- **Attributes that matter:** id (`NOTE_ID`, the file name); the `journal:<id>` citations in the text. Any structure beyond that belongs to the agent.
- **Relations:** cites entries; only the dream writes or retires it.
- **Where:** `src/trama/knowledge.py`: `KNOWLEDGE`, `NOTE_ID`, `read_notes`.

### Dream run (`Round`)

- **What:** a day's context, as the model reads it and as `apply` checks it.
- **Attributes that matter:** `data` (`RoundData`): `day`, `revision` (commit), `entries` (each with `closes`), `dreamed`, `corrected`, `context` (one `TextFile` or `BoundedFile` per file in `CONTEXT`), `notes`, `prompt`.
- **Relations:** answered by an `Answer`; applying it produces `Applied` and a block of the report.
- **Where:** `src/trama/dream/context.py`: `Round`, `RoundData`, `prepare`, `read_round`, `pending`, `round_day`.

### Model answer (`Answer`, `Operation`)

- **What:** what the model proposes for the run.
- **Attributes that matter:** `summary`; each `Operation` has `op`, `reason`, `sources` (entry ids) and, depending on its kind, `id`, `text`, `file`, `number`, `after`.
- **Relations:** checked against the `Round` and the Journal ids.
- **Where:** `src/trama/dream/answer.py`: `Answer`, `Operation`, `extract`, `parse`, `edit_bounded`.

### Dream report (no type; text)

- **What:** the operational record of a run, `memory/dream/YYYY-MM-DD.md`. It belongs to no level and is not indexed.
- **Attributes that matter:** the `<!-- dream day=… revision=<40-hex> format=1 -->` header, the summary, `## Read`, `## Changes`.
- **Where:** `src/trama/dream/apply.py`: `DREAMS`, `render_report`.

### Accepted write (`Entry`, `DreamRound`)

- **What:** the gate's result: the entry the change adds, or the run (day and closed ids).
- **Where:** `src/trama/journal/check.py`: `check`; `src/trama/validate.py`: `check_dream`, `DreamRound`.

### Record and passage (`Record`, `Evidence`)

- **What:** what recall searches (an L2 note or an L3 entry) and what it returns (up to 4 passages with exact lines).
- **Where:** `src/trama/memory/records.py`: `Record`, `load_records`; `src/trama/memory/search.py`: `Evidence`, `search`; `src/trama/memory/recall.py`: `Recall`.

### Published snapshot (`Publication`)

- **What:** the index and the L2/L3 files of one commit, active on the server's machine.
- **Attributes that matter:** `commit`, `day`, `index_revision`.
- **Where:** `src/trama/server/snapshot.py`: `publish`, `publish_upload`, `Package`, `Publication`.

## Lifecycle

### An entry

```mermaid
stateDiagram-v2
    [*] --> Loose: trama journal add / new file (check_new)
    Loose --> OnMain: trama validate --expect entry (check) and merge
    OnMain --> Closed: dream run of its day (close)
    Closed --> Closed: trama dream run --again (read again, unchanged)
    OnMain --> Corrected: new entry with fixes
    Closed --> Corrected: new entry with fixes
```

- **Loose → on `main`:** a PR with one commit and one file; the gate compares it with the Journal of the current `BASE` (`journal/check.py`: `check`).
- **On `main` → closed:** `apply` closes exactly the files the `Round` prepared (`Round.closing`, `journal/compaction.py`: `close`). An entry that arrives later stays loose until the next run.
- **Corrected:** nothing changes in the entry; the correction is another entry, from today, with `fixes`.

### A day

```mermaid
stateDiagram-v2
    [*] --> Today
    Today --> Pending: the day ends with loose files
    Today --> Closed: the day ends with no loose files
    Pending --> Closed: dream run (one commit per day, oldest first)
    Closed --> Pending: a late entry arrives
    Closed --> Closed: --again (the report gets a new block)
```

Today is never dreamed (`dream/context.py`: `round_day`; `validate.py`: `_report`). `pending` (`dream/context.py`) is the whole state: there is no cursor.

### A model answer

Proposed → `extract`/`parse` → refused (`AnswerError`, one new attempt with the problems in `dream/run.py`: `ask`) or accepted → `apply`, which still refuses if the run's JSON does not have the shape of what `prepare` prints (`dream/context.py`: `read_round`) or if the checkout changed since `prepare` (`dream/apply.py`: `_same_as_prepared`).

### A snapshot

Package in `/tmp` → `unpack` (checksum, limits, only L2/L3 Markdown) → `rebuild` in staging → `rename` into `snapshots/` → `os.replace` of `/data/active` → the previous one stays, older ones are pruned (`server/snapshot.py`: `publish`, `_prune`).

## Rules

1. **The Journal only grows.** Nothing edits or deletes an entry; closing a day appends byte for byte to the end of the day file. Enforced by `journal/compaction.py`: `check` and, in the gate, `validate.py`: `check_dream`.
2. **An id never changes.** With a header, it is the header's; without one, it comes from the day and the title, in an order closing does not alter (`journal/entries.py`: `entries`, `_RANKS`). Tested in `tests/journal/test_entries.py`: `test_ids_survive_the_compaction`.
3. **Correcting is appending.** A correction is a new entry with `fixes` pointing to an entry that exists (`journal/entries.py`: `check_new`).
4. **A new entry is a new file, in its day, within the window.** Id, name, title and `at` agree; `at` is in the `journal.timezone` time zone, not in the future (5 minutes of slack, `_CLOCK_SKEW`) and at most `accept_days` before today (`journal/entries.py`: `check_new`, `check_recent`).
5. **Id and key are unique in the Journal.** Two headers with the same id are an error (`entries`); a new entry repeats neither an id nor a `key` (`check_new`). The gate reserves nothing: whoever merges runs it again, one merge at a time.
6. **Today is never dreamed.** A day is pending only before today (`dream/context.py`: `pending`, `round_day`; `validate.py`: `_report`).
7. **An answer is valid whole or not at all.** Every operation has a `reason` and at least one source that exists; numbers and `after` refer to the context; each note and each bounded-file entry changes at most once; the bounded files end within their limits; the `summary` and each `reason` hold no HTML comment and no `##` line, and a `reason` is one line, so they cannot pass for the report's structure (`dream/answer.py`: `_report_marks`). An answer that breaks a rule is refused whole (`dream/answer.py`: `parse`). That the model never writes files is technical: see `ARCHITECTURE.md`, *Technical invariants* 2.
8. **Every citation points to an entry that exists.** In notes, in the `summary`, in each `reason`, in texts and in the report (`dream/answer.py`: `_missing`; `validate.py`: `_Citations.check`). A note written by the dream cites at least one entry.
9. **The dream changes only what is its own.** Notes, bounded files, the day file and the report; never `AGENTS.md`, `SOUL.md`, `trama.toml` or the engine (`validate.py`: `check_dream`).
10. **`apply` only accepts a run with the shape of `prepare`, and only closes what the model read.** The run's JSON comes back through `read_round`, which refuses another format, another shape or a `context` that is not exactly `CONTEXT`, with its limits (`dream/context.py`: `read_round`). If an entry, a note or a bounded file changed since `prepare`, it refuses (`dream/apply.py`: `_same_as_prepared`).
11. **The report only grows** and is written by the code, never by the model (`dream/apply.py`: `render_report`; `validate.py`: `check_dream`).
12. **A snapshot never goes back.** `publish` refuses a day earlier than the published one and another commit for the same day (`server/snapshot.py`: `_already_published`).
13. **Only the owner signs in to the server.** The GitHub id is checked when the token is issued and on every call (`server/app.py`: `GitHubOwner`, `GitHubOwnerOAuth`).
14. **A description file is not part of the collection.** A `README.md` or `TEMPLATE.md` in `memory/journal/` or `memory/knowledge/` is neither an entry nor a note, and the dream, recall and the gate all ignore it the same way (`config.py`: `DESCRIPTIONS`, in `knowledge.py`: `read_notes`, `journal/add.py`: `read_journal`, `git.py`: `GitRepository.journal` and `memory/records.py`: `source_files`).
15. **The files and the index answer the same.** The index is only a faster way to answer: the same search finds the same records both ways, ignoring accents and case. Both build FTS5 with the same tokenizer (`memory/sqlite.py`: `TOKENIZER`, in `memory/search.py`: `_rank` and `memory/index.py`: `_write_index`).
