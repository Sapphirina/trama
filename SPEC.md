# trama: specification, format 1

trama keeps the long-term memory of an AI agent in a git repository, as plain Markdown. This document is the contract between the engine (this package) and a memory repository. Anything not written here is an implementation detail.

## The model

The memory is **one log and what is derived from it**.

- **The Journal is the log.** It only grows. Each entry has an id that never changes. A correction is a new entry that points to the one it corrects.
- **The index is a deterministic projection.** It is rebuilt from the files of a checkout and holds no state of its own.
- **The dream is a projection made by a model.** It reads the entries not yet dreamed, learns from them (the KnowledgeDB and the bounded context files) and closes them into their day, in a single commit. Its only state is the layout of the Journal itself.
- **Only two kinds of write reach the main branch:** *add an entry* and *a dream round*. A gate checks each one against the kind its caller expects, with the code and the lock file of the base, never of the change.

### Memory levels

The records are grouped in three levels, by how they reach the agent:

| Level | What | How it reaches the agent |
| --- | --- | --- |
| **L1** | The four context files: `AGENTS.md`, `SOUL.md`, `MEMORY.md` and `USER.md`. | Loaded whole at every wake-up, in reading order. The engine changes only the bounded ones, in a dream round. |
| **L2** | The KnowledgeDB: durable notes, each citing the Journal entries it comes from. | Recall, `-l2`. The engine writes it only in a dream round. |
| **L3** | The Journal: the entries, as written. | Recall, `-l3`. It only grows, through *add an entry*; the dream moves entries into their day without changing them. |

Memory moves up: an entry enters L3, and the dream learns from it into L2 and the bounded files of L1. Recall searches only L2 and L3, because L1 is already loaded. The dream's reports belong to no level: they are operational records, not recalled.

## The repository

```
trama.toml                                  the settings of this memory
AGENTS.md                                 the agent's instructions (context file)
SOUL.md                                   who the agent is (context file)
MEMORY.md                                 the agent's notes: bounded, 2200 characters
USER.md                                   the person: bounded, 1375 characters
memory/journal/YYYY/MM/DD/HHMM-slug.md    an entry not yet dreamed (an entry file)
memory/journal/YYYY/MM/YYYY-MM-DD.md      the entries of a day already dreamed (a day file)
memory/knowledge/<id>.md                  a KnowledgeDB note
memory/dream/YYYY-MM-DD.md                the report of the dream round of a day
```

The paths are fixed by the format. A `README.md` or a `TEMPLATE.md` under `memory/journal/` or `memory/knowledge/` describes its collection and is not part of it: it is neither an entry nor a note, and neither the dream nor recall reads it.

## trama.toml

```toml
format = 1                       # the format of this document; trama refuses any other

[journal]
timezone = "UTC"   # the agent's local time, an IANA name; default "UTC"
accept_days = 1                  # how many days before today a new entry may be dated

[dream]
model = "provider/model"         # for an OpenAI-compatible chat completions API
base_url = "https://openrouter.ai/api/v1"   # https only; http only on loopback
api_key_env = "OPENROUTER_API_KEY"   # the name of the variable, never the key
prompt = "path/to/dream-prompt.md"   # the agent's own instructions; a path inside the repository
backlog_alarm = 3                # warn when this many days wait to be dreamed
reasoning_effort = "medium"      # optional: none, minimal, low, medium, high or xhigh
```

**The context files** are part of the format, not a setting: every wake-up loads `AGENTS.md`, `SOUL.md`, `MEMORY.md` and `USER.md`, in this order.

**Bounded memory.** `MEMORY.md` (2200 characters) and `USER.md` (1375) are bounded: a list of short entries separated by a line holding only `§`, within the limit counted as Unicode code points, not bytes. Entries are numbered from 1 in file order. The dream may change the bounded files; it never changes `AGENTS.md` or `SOUL.md`. `trama memory status --check` exits 1 when a bounded file is over its limit or holds an empty entry; an empty file has no entries and passes.

## The Journal

### An entry

```markdown
## The title · 09:20
<!-- journal id=2026-12-29-0920-the-title at=2026-12-29T09:20+00:00 by=session/claude-code -->

The text.
```

- **The title line** is `## <title> · HH:MM`, in the local time of `journal.timezone`.
- **The header** is an HTML comment directly *below* the title, so that it travels with its entry when files are joined. Its fields are `key=value`, separated by spaces, with no spaces inside a value:
  - `id`: `YYYY-MM-DD-HHMM-<slug>`. The slug is the title in lowercase ASCII, with every run of other characters replaced by `-`, up to 60 characters. A new entry needs a title with letters or digits; an entry from an earlier format whose title has none gets the slug `entry`.
  - `at`: the ISO 8601 time with the offset of `journal.timezone`.
  - `by`: who wrote it, for example `session/claude-code` or `routine/nightly-check`.
  - `key` (optional): the key of an occurrence, for example `nightly-check@2026-12-05T23:00`. A writer that retries produces the same key, and the second write is refused.
  - `fixes` (optional): the id of the entry this one corrects.
- **A blank line and the text follow the header.**

**An entry without a header** comes from an earlier format and is read as it is. Its id is the day and the slug of its title, with `HHMM` when the title has a time. When two such ids collide, the later ones get `~2`, `~3`.

### Adding an entry

A new entry is **one new file** `memory/journal/YYYY/MM/DD/HHMM-<slug>.md`, in the folder of its day, with exactly one entry. It is accepted when:

- the id, the file name, the title and `at` agree with each other, and `at` is in `journal.timezone`;
- `at` is not in the future (a few minutes of clock skew are tolerated) and is at most `accept_days` days before today;
- no entry of the Journal has the same `id`, or the same `key`;
- `fixes`, when present, names an entry that exists.

One file per entry means two writers never touch the same file, so concurrent writes never conflict. The check compares the new entry with the Journal of the base as it is now, so an entry written on an older base is still accepted.

### Closing a day

An entry file is an entry **not yet dreamed**. Closing appends entry files to the file of their day, in name order, separated by a blank line, byte for byte, and removes them. The day file only grows at its end. A day may hold a day file and entry files at the same time: an entry that arrived after its day was dreamed stays a file until the next round.

### Citing an entry

Anything that cites the Journal (a KnowledgeDB note, a dream report) cites an entry by its id: `journal:<id>`. Ids survive closing, so a citation never needs to be rewritten.

## The KnowledgeDB

A note is `memory/knowledge/<id>.md`, where the id has up to 64 characters among lowercase ASCII letters, digits, `-` and `_`, and starts with a letter or a digit. The engine requires only that every `journal:<id>` in a note names an entry that exists, and that a note written by the dream cites at least one. The structure of a note beyond that belongs to the agent and its dream prompt.

## The dream

### What is pending

**A day is pending when it is before today and still has entry files.** Rounds take pending days one at a time, oldest first, one commit per day. Today is never dreamed by a scheduled round: it is still being written.

### A round

1. **Prepare.** The engine reads the working tree of a checkout of the base, names its `HEAD` as the round's revision, and builds the context of the day. The engine does not check that the tree is clean: an uncommitted change is read as if it were in `HEAD`, and the gate judges the commit that results. The context holds:
   - the entry files of the day, which are the entries to learn from;
   - the entries already in the day file, as context only;
   - the entries that the day's entries correct (`fixes`);
   - the context files, with the entries of the bounded ones numbered;
   - every KnowledgeDB note;
   - the agent's dream prompt.
2. **Propose.** A model, through the API in `[dream]` or an agent that reads the context, answers with the operations below.
3. **Apply.** The engine checks that the entries, the notes and the bounded files are still those it prepared, validates the operations, applies them, closes exactly the entry files it prepared and writes the report.
4. **Gate and commit.** The change is checked as a *dream round* and pushed by the workflow. A dream round never enters through an automatic pull request.

Today, every note fits in one call. When a KnowledgeDB outgrows one, prepare will send the note list and the notes found relevant by search instead; that is a future revision of this format.

### The answer of the model

```json
{
  "format": 1,
  "day": "2026-12-28",
  "summary": "What this round learned, in a few sentences.",
  "operations": [
    {"op": "write_note", "id": "forum", "text": "# ...", "reason": "...", "sources": ["2026-12-28-1551-..."]},
    {"op": "retire_note", "id": "old-rule", "reason": "...", "sources": ["..."]},
    {"op": "add_entry", "file": "MEMORY.md", "text": "...", "after": 14, "reason": "...", "sources": ["..."]},
    {"op": "replace_entry", "file": "MEMORY.md", "number": 15, "text": "...", "reason": "...", "sources": ["..."]},
    {"op": "remove_entry", "file": "USER.md", "number": 3, "reason": "...", "sources": ["..."]}
  ]
}
```

- `day` is the day that was prepared. `operations` may be empty: the day is closed all the same.
- Every operation has a `reason` and at least one source, which is the id of an entry of the Journal.
- The report's structure belongs to the engine: the `summary` and each `reason` hold no HTML comment (`<!--`) and no line that starts with `##`, and a `reason` is one line.
- `write_note` creates or replaces a whole note. `retire_note` removes it.
- `number` and `after` refer to the entries of a bounded file **as they were in the context**. `after` is optional (the default is the end); `after: 0` places the entry first. An entry is changed by at most one operation.
- After the operations, every bounded file must be within its limit.
- An answer that breaks any of these rules is refused as a whole, and nothing is written.

### The report

`memory/dream/YYYY-MM-DD.md` is written by the engine, never by the model:

```markdown
<!-- dream day=2026-12-28 revision=<40-hex commit> format=1 -->

<summary>

## Read
- journal:<id>

## Changes
- write_note `forum`: <reason> (journal:<id>)
- replace_entry MEMORY.md [15]: <reason> (journal:<id>)
```

A day dreamed again (`--again`, or a late entry) adds a new section to the end of its report; a report never loses text. Reports are operational records: they are not part of the Journal and are not indexed.

## Recall

Recall searches two kinds of record: each KnowledgeDB note, whose id is its file name, and each Journal entry, whose id is its entry id, whichever file holds it. A passage found by recall is cited the same way the notes cite: `journal:<id>` for an entry.

`trama memory search "text" [-l2] [-l3] [--day YYYY-MM-DD ...]` returns at most four passages, each with its id, level, path and inclusive line range, and the exact text of those lines. Without `-l2` or `-l3` it searches both levels; `--day` keeps the Journal entries of that day, and may be repeated for up to four days, which share the four passages.

### The index

`trama index build` writes an SQLite FTS5 index of the records to `.local/memory.sqlite`, which is never committed. Its revision is a digest of the content of the files it was built from. The index is only a faster way to answer: a search whose index does not match the files reads the files instead. A search by day always reads the files, because the index has no dates.

### The server

`trama server` serves recall as one read-only MCP tool, `query_memory`, over the snapshot that `trama index publish` made active. `publish` receives an archive of the notes and the Journal at one commit, checks its checksum, rebuilds the index from it, checks that the index has that revision, and switches the active snapshot atomically. It refuses an older day, or another commit for the published day. The server answers only from a published snapshot whose index matches its files. After switching, `publish` keeps the active snapshot and the one it replaced, which a query may still be reading, and removes the older ones.

## The gate

`trama validate --expect entry|dream BASE HEAD` reads only git objects, compares `HEAD` with the merge base of `BASE` and `HEAD`, and refuses anything that is not the expected kind:

- **entry:** exactly one added regular file, accepted as in *Adding an entry*.
- **dream:**
  - it removes some entry files of one day `D` before today, and appends exactly their text to the day file of `D`;
  - it adds or extends `memory/dream/D.md`;
  - it may add, change or remove `memory/knowledge/*.md`, and change bounded context files within their limits;
  - every `journal:<id>` it writes names an entry that exists;
  - nothing else changes.

Neither kind may touch `trama.toml`, the engine, its lock file or the CI configuration. The gate must run the engine and the lock file of `BASE` (for example from `git archive BASE`), never those of `HEAD`. Its settings are the `trama.toml` of `BASE`.

The gate reserves nothing: two entries checked at the same time against the same base could both carry the same `key`. Whoever merges runs the gate again against the base as it is at merge time, one merge at a time.

## Versioning

`format` in `trama.toml`, in the dream answer and in the report header names this document. A change that an existing repository or model answer could break is a new format. trama reads its own format and refuses any other with a clear message.
