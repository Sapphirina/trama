# Glossary

The engine's terms and the name of each one in the code. The formal source is [`SPEC.md`](../SPEC.md); this file only links the word in the docs to the name in the code. Everything in this repository is in English: code, docs, messages, commits and PRs.

## Memory repository and configuration

| Code | Term | Where | Meaning |
| --- | --- | --- | --- |
| `Config` | configuration | `config.py` | The `trama.toml` as read: `Policy` + `DreamSettings`. |
| `CONFIG` | `trama.toml` | `config.py` | The configuration file at the root of the memory repository. |
| `FORMAT` | format | `config.py` | The version of `SPEC.md` (currently 1), in `trama.toml`, in the model's answer and in the report header. |
| `Policy` | entry rules | `config.py` | Time zone (`timezone`) and acceptance window (`accept_days`) of a new entry. |
| `accept_days` | acceptance window | `config.py`: `Policy` | How many days before today a new entry may still be dated. |
| `DreamSettings` | `[dream]` | `config.py` | Model, `base_url`, `api_key_env`, `prompt`, `backlog_alarm`, `reasoning_effort`. |
| `ContextFile` | context file | `config.py` | One of the four files loaded on every wake-up (L1). |
| `CONTEXT` | the four context files | `config.py` | `AGENTS.md`, `SOUL.md`, `MEMORY.md`, `USER.md`, in that order; fixed by the format. |
| `DESCRIPTIONS` | description file | `config.py` | `README.md` and `TEMPLATE.md`: they describe the collection and are neither an entry nor a note. |
| `Config.bounded` | bounded file, bounded memory | `config.py` | `MEMORY.md` (2200) and `USER.md` (1375): short entries separated by `§`. |
| `SEPARATOR` | `§` | `memory/status.py` | The line that separates the entries of a bounded file. |
| `bounded_entries` | bounded-file entries | `memory/status.py` | The items of `MEMORY.md`/`USER.md`, numbered from 1. Not to be confused with a Journal entry. |
| `inside` | inside the root | `paths.py` | A path under the memory repository's root: not absolute, no `..`, no symbolic link; otherwise `PathError`. |
| `Level` | level (L1, L2, L3) | `memory/records.py` | In the code only `"L2"` and `"L3"`; L1 is the context files, which search does not read. |

## Journal (L3)

| Code | Term | Where | Meaning |
| --- | --- | --- | --- |
| `JOURNAL` | Journal | `journal/layout.py` | The append-only log, in `memory/journal/`. |
| `Entry` | entry | `journal/entries.py` | A Journal entry, with a stable id, wherever it is. |
| `Header` | header | `journal/entries.py` | The `<!-- journal id=… at=… by=… -->` comment right below the title. |
| `Title` | title | `journal/entries.py` | The `## Title · HH:MM` line; `clock` is `HH:MM`, `hhmm` is `HHMM`. |
| `Entry.id` | id | `journal/entries.py` | `YYYY-MM-DD-HHMM-slug`; never changes. Without a header, it comes from `title_id`, with `~2`, `~3` on collision. |
| `slugify` | slug, subject | `journal/entries.py` | The title in lowercase ASCII with hyphens, up to 60 characters. |
| `Header.by` | author | `journal/entries.py` | Who wrote it: `session/…`, `routine/…`. |
| `Header.key` | occurrence key | `journal/entries.py` | Makes a retrying writer's write idempotent. |
| `Header.fixes` | correction, erratum | `journal/entries.py` | The id of the entry this one corrects. Messages may call it an "erratum"; the code and docs say `fixes`. |
| `citations` | citation, `journal:<id>` | `journal/entries.py` | How notes and reports cite an entry. |
| `Layout` `"entry"` | entry file, loose file | `journal/layout.py` | `YYYY/MM/DD/HHMM-slug.md`: an entry not yet dreamed. |
| `Layout` `"day"` | day file | `journal/layout.py` | `YYYY/MM/YYYY-MM-DD.md`: the day's entries already dreamed. |
| `JournalFile` | — | `journal/layout.py` | Layout and date of a Journal file, from its path. |
| `JournalEntry` | — | `journal/layout.py` | Position (lines) of an entry within a file, before it has an id. Not `Entry`. |
| `close` | closing the day | `journal/compaction.py` | Appends the loose files to the end of the day file, byte for byte, and removes them. |
| `NewEntry` | — | `journal/add.py` | What `trama journal add` received, before it becomes a file. |
| `check_new` | new-entry rules | `journal/entries.py` | Format, id/file/title/`at` agreement, window, uniqueness of id and key, existing `fixes`. |

## KnowledgeDB (L2)

| Code | Term | Where | Meaning |
| --- | --- | --- | --- |
| `KNOWLEDGE` | KnowledgeDB | `knowledge.py` | `memory/knowledge/`: one Markdown note per subject. |
| `NOTE_ID` | note id | `knowledge.py` | Up to 64 `[a-z0-9_-]` characters, starting with a letter or digit; it is the file name. |
| `read_notes` | note | `knowledge.py` | A note has no type of its own: it is a `dict[str, str]` from id to text. |

## Dream

| Code | Term | Where | Meaning |
| --- | --- | --- | --- |
| `pending` | pending day | `dream/context.py` | A day before today that still has loose files. |
| `backlog_alarm` | backlog alarm | `config.py`: `DreamSettings` | How many pending days turn on the `alarm` of `trama dream pending`. |
| `Round` | run, run context | `dream/context.py` | The JSON that `prepare` builds and `apply` checks. |
| `prepare` | prepare | `dream/context.py` | Reads the working tree of a checkout, names its `HEAD` as the revision and builds a day's `Round`. |
| `round_day` | run day | `dream/context.py` | The requested day or the oldest pending one; never today. |
| `read_round` | — | `dream/context.py` | Reads back the JSON that `trama dream prepare` printed and refuses another format, another shape or a `context` other than `CONTEXT`. |
| `Model` | model | `dream/model.py` | The `Protocol` of whoever answers; `OpenAICompatible` is the real implementation. |
| `ENGINE` | engine prompt | `dream/run.py` | The fixed system message; the agent's prompt comes from `dream.prompt`. |
| `Answer` | model answer | `dream/answer.py` | `summary` + `operations`, already checked. |
| `Operation` | operation | `dream/answer.py` | `write_note`, `retire_note`, `add_entry`, `replace_entry`, `remove_entry`, with `reason` and `sources`. |
| `AnswerError` | answer refusal | `dream/answer.py` | Lists every problem, for the next attempt. |
| `apply` | apply | `dream/apply.py` | Writes notes, bounded files, the day's closing and the report. |
| `Applied` | — | `dream/apply.py` | What a run changed, by path. |
| `DREAMS` | dream report | `dream/apply.py` | `memory/dream/YYYY-MM-DD.md`, written by the code, append-only. |
| `--again` | dream again | `cli.py`, `prepare(again=…)` | Redoes the run of a day already closed. |

## Gate

| Code | Term | Where | Meaning |
| --- | --- | --- | --- |
| `validate` (command) | gate | `cli.py`, `validate.py`, `journal/check.py` | `trama validate --expect entry\|dream BASE HEAD`. |
| `check` | entry gate | `journal/check.py` | Accepts only one new entry. |
| `check_dream` | dream gate | `validate.py` | Accepts only one dream run. |
| `DreamRound` | accepted run | `validate.py` | Day and closed ids the gate accepted. Not `Round`. |
| `GitRefError` | — | `git.py` | A `BASE` or `HEAD` given to the gate names no commit. |
| `Repository` | — | `git.py` | `Protocol` for reading through git objects; `GitRepository` is the real one. |
| `Change` | — | `git.py` | A path changed between two commits, with status and mode. |

## Recall, index and server

| Code | Term | Where | Meaning |
| --- | --- | --- | --- |
| `recall` | recall, search | `memory/recall.py` | `trama memory search`: the index when it matches the files, otherwise the files. |
| `Record` | record | `memory/records.py` | A searchable note (L2) or entry (L3). |
| `Evidence` | passage | `memory/search.py` | A cited passage with id, level, path and inclusive lines. |
| `connect` | — | `memory/sqlite.py` | Opens a recall SQLite in defensive mode and refuses (`RecallError`) an SQLite without it. |
| `TOKENIZER` | FTS5 tokenizer | `memory/sqlite.py` | `unicode61 remove_diacritics 2`: search ignores accents and case, the same in the files and in the index. |
| `rebuild` | `trama index build` | `memory/index.py` | Rebuilds `.local/memory.sqlite` (`DATABASE`). |
| `source_stamp` | index revision, stamp | `memory/index.py` | With `content=True`, the revision (content digest); without, the metadata stamp. |
| `publish` | publishing the snapshot | `server/snapshot.py` | `trama index publish`: checks the package, rebuilds the index and switches `/data/active`. |
| `Package` | package | `server/snapshot.py` | What `trama index publish` receives: archive, commit, day, revision and sha256. |
| `Publication` | receipt | `server/snapshot.py` | `publication.json`: commit, day, `index_revision`. |
| `memory_search_tool` | `query_memory` | `server/query_tool.py` | The read-only MCP tool. |
| `GitHubOwner` | owner | `server/app.py` | Only the `TRAMA_MCP_GITHUB_OWNER_ID` account may sign in. |
| `ServerSettings` | `TRAMA_MCP_*` variables | `server/app.py` | What the server reads from the environment, once, at startup (`read_settings`). |

## Prose and code

- **"Closing the day"** in prose; `close` in the code, in the `compaction` module. "Compaction" appears in the READMEs as a synonym: prefer "closing".
- **"Loose file"** in the READMEs, "entry file" in the SPEC; in the code, the `"entry"` layout and `is_entry_file`.
- **"Entry"** has two senses: a Journal entry (`Entry`) and an item of a bounded file (`bounded_entries`, `add_entry`). Say "bounded-file entry" for the second.
- **"Revision"** has two senses: the commit the `Round` was prepared from (`revision` in `dream/context.py`, in the report header) and the index digest (`index_revision`, `source_stamp(content=True)`).
- **"Annotation date"** (`annotation_dates`, `query_journal_days(journal_dates=…)`) is the entry's day, `Entry.day`.
- **"Erratum"** in error messages is `fixes`.

## Not in the code

- **The agent and its repository:** the agent's name, the memory repository's and the organization's, names of routines, of people and of files of the memory repository. They may appear in test fixtures and in READMEs, never in `src/`. `trama` as the name of the engine and the CLI, and `query_memory`, belong to the format.
