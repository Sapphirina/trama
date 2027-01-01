# Architecture

trama is the **engine** of a long-term memory kept in a git repository: a Python package (`trama`) with a `click` CLI (`trama`) as its single entry point. It is not the agent: identity, content and the dream prompt live in the memory repository, which pins a version of the engine and runs it in its workflows (`trama validate`, `trama dream run`, `trama index publish`). The core uses only the standard library and `click`; the MCP server (`server/`) comes from the `server` extra. The contract is [`SPEC.md`](../SPEC.md).

Where the engine fits:

```mermaid
flowchart LR
    subgraph memory_repo["Memory repository"]
        toml["trama.toml"]
        ctx["Context files<br/>AGENTS.md, MEMORY.md, USER.md…"]
        jr["memory/journal/"]
        kn["memory/knowledge/"]
        dr["memory/dream/"]
        prompt["dream prompt"]
        wf["workflows: CI, dream, deploy"]
        pin[".trama-version"]
    end

    subgraph runtime["trama (this repository)"]
        cli["trama (CLI)"]
    end

    rel["GitHub release<br/>wheel + hashed requirements + SHA256SUMS"]
    llm["OpenAI-compatible API<br/>(OpenRouter)"]
    host["Server host<br/>trama server + /data"]
    clients["ChatGPT · Claude Code · OpenCode"]
    sessions["Sessions and routines<br/>(write entries)"]

    runtime -- "tag vX.Y.Z" --> rel
    pin -. pins .-> rel
    wf -- "installs" --> rel
    wf -- "trama validate / dream / index" --> cli
    cli -- "reads and writes" --> memory_repo
    cli -- "dream run" --> llm
    wf -- "trama index publish" --> host
    clients -- "MCP query_memory<br/>GitHub OAuth" --> host
    sessions -- "trama journal add / PR" --> jr
```

## Modules

| Path | Role |
| --- | --- |
| `src/trama/__main__.py` | `python -m trama`: calls the same `main` as the `trama` CLI. |
| `src/trama/cli.py` | The `trama` CLI. Reads arguments, builds `Settings` (root, `trama.toml`, clock), calls the package, prints JSON and turns `ValueError` and `subprocess.CalledProcessError` into a message with exit code 1 (`_refusals`). |
| `src/trama/config.py` | Reads `trama.toml` into `Config`, `Policy`, `DreamSettings`; fixes `CONFIG`, `FORMAT`, `CONTEXT`, `DESCRIPTIONS`, `REASONING_EFFORTS`. |
| `src/trama/git.py` | `Repository` (`Protocol`) and `GitRepository`: reads commits through git objects only, for the gate. `Change`, `REGULAR`. |
| `src/trama/knowledge.py` | `KNOWLEDGE`, `NOTE_ID`, `read_notes`. |
| `src/trama/paths.py` | `inside`, `PathError`: a path under the root, refused when it is absolute, goes up with `..` or crosses a symbolic link. |
| `src/trama/validate.py` | The gate for a dream run: `check_dream`, `DreamRound`, `GateError`. |
| `src/trama/journal/layout.py` | Paths (`JOURNAL`, `ENTRY_NAME`), layouts (`JournalFile`) and splitting a file into entries (`journal_entries`), aware of code blocks; `JournalError`, the base of the Journal errors. |
| `src/trama/journal/entries.py` | Title, header, id, slug, citations; `entries` (every entry with its id) and `check_new` (new-entry rules). |
| `src/trama/journal/add.py` | `read_journal` (the working tree's Journal) and `add` (writes an entry). |
| `src/trama/journal/check.py` | The gate for an entry: `check`. |
| `src/trama/journal/compaction.py` | Closing the day: `close`, `check`, `day_path`. |
| `src/trama/journal/query.py` | `in_order`, `between`, `by_ids`. |
| `src/trama/dream/context.py` | `pending`, `round_day`, `backlog_alarm`, `prepare` → `Round` (`RoundData`); `read_round` (the JSON coming back in `apply`); `revision` (the checkout's commit); `DreamError`. |
| `src/trama/dream/model.py` | `Model` (`Protocol`) and `OpenAICompatible` (chat completions over `urllib`, injectable `post`; `from_settings` reads the key from a given `environ`). |
| `src/trama/dream/answer.py` | `extract`, `parse` → `Answer`; `edit_bounded`; `AnswerError`. |
| `src/trama/dream/apply.py` | `apply` → `Applied`; `render_report`; `DREAMS`. |
| `src/trama/dream/run.py` | `ENGINE`, `ask` (one new attempt), `run`. |
| `src/trama/memory/records.py` | `Record`, `Level`, `COLLECTIONS`, `source_files`, `load_records`, `RecallError`. |
| `src/trama/memory/search.py` | In-memory FTS5 ranking and budgeted passages: `search`, `render_evidence`, `query_journal_days`, `Evidence`. |
| `src/trama/memory/sqlite.py` | How recall opens SQLite: `connect` (defensive mode, refuses an SQLite without it) and `TOKENIZER`, the same FTS5 for searching the files and the index. |
| `src/trama/memory/index.py` | The persistent `.local/memory.sqlite` index: `rebuild`, `query_index`, `current_index`, `source_stamp`. |
| `src/trama/memory/recall.py` | `recall`: the index if it matches the files, otherwise the files; `level_of`. |
| `src/trama/memory/status.py` | Size of the context files and entries of the bounded ones: `status`, `render`, `bounded_entries`, `bounded_text`, `missing_bounded`. |
| `src/trama/server/errors.py` | `ServerError`, the refusal of a snapshot or of a `TRAMA_MCP_*` variable. |
| `src/trama/server/snapshot.py` | `publish`, `publish_upload` (they receive a `Package`), `unpack`: atomic switch of the snapshot in `/data`. |
| `src/trama/server/query_tool.py` | The `query_memory` MCP tool (`memory_search_tool`, with an injectable `current`). |
| `src/trama/server/app.py` | `ServerSettings`, `read_settings`, `create_server`: FastMCP app, single-owner GitHub OAuth, `/healthz`, `/readyz`, `serve`. |
| `tests/` | Mirrors `src/`. `tests/conftest.py`: the `root`, `memory_root` and `dream_root` fixtures; `tests/trama_toml.py`: the tests' `trama.toml`; `tests/memory_tree.py` and `tests/dream_tree.py`: the minimal trees. |

## Dependencies

Checked against the imports (`rg '^(from|import) trama' src`):

```mermaid
flowchart TD
    main["__main__.py"]
    cli["cli.py"]
    config["config.py"]
    git["git.py"]
    knowledge["knowledge.py"]
    paths["paths.py"]
    validate["validate.py"]

    subgraph journal["journal/"]
        layout["layout"]
        entries["entries"]
        add["add"]
        check["check"]
        compaction["compaction"]
        query["query"]
    end

    subgraph dream["dream/"]
        context["context"]
        model["model"]
        answer["answer"]
        apply["apply"]
        run["run"]
    end

    subgraph memory["memory/"]
        records["records"]
        search["search"]
        sqlite["sqlite"]
        index["index"]
        recall["recall"]
        status["status"]
    end

    subgraph serverpkg["server/ (server extra)"]
        app["app"]
        tool["query_tool"]
        snapshot["snapshot"]
        errors["errors"]
    end

    main --> cli
    cli --> config & git & validate & journal & dream & memory
    cli -. lazy import .-> snapshot & app
    config --> paths
    git --> layout & config
    knowledge --> config & paths
    entries --> layout & config
    add --> entries & layout & config & paths
    check --> git & entries & config
    compaction --> layout
    query --> entries
    validate --> config & git & compaction & entries & layout & knowledge & apply
    context --> config & add & entries & layout & knowledge & status & paths
    model --> config & context
    answer --> config & context & entries & knowledge & status
    apply --> config & answer & context & add & compaction & entries & knowledge & status & paths
    run --> config & answer & apply & context & model & add & entries
    records --> config & entries & layout & knowledge
    sqlite --> records
    search --> records & sqlite
    index --> records & search & sqlite & paths
    recall --> index & records & search & paths
    status --> config & paths
    tool --> index & records & search
    app --> errors & tool & index
    snapshot --> errors & index & records
```

- **Direction:** `paths` and `journal/layout` are the base, and import nothing from `trama`; `config` imports only `paths`; `journal/` → `config` (and `journal/check` → `git`); `knowledge` → `config` (only `DESCRIPTIONS`); `memory/` → `journal`, `knowledge`, `config`; `dream/` → `journal`, `knowledge`, `memory.status`, `config`; `validate` → `journal`, `dream.apply` (only `DREAMS`), `git`, `knowledge`; `cli` → everything.
- **`server/` depends only on `memory/` and its own `server/errors`**, and nothing in the core imports `server/`. The CLI imports it inside `index_publish` and `server`, so the core runs without the `server` extra (`mcp`, `fastmcp`, `py-key-value-aio`; `httpx`, `cryptography`, `starlette`, `pydantic`, `anyio` arrive through them).
- **`git.py` and `journal/check.py` form a package cycle** (`git` → `journal.layout`, `journal.check` → `git`), with no module cycle: `journal/__init__.py` imports nothing.
- **External services:** `git` (subprocess, in `git.py` and `dream/context.py`: `revision`), an OpenAI-compatible API (`dream/model.py`), GitHub (`server/app.py`), and the standard library's SQLite with FTS5.

## Flows

### The log and its projections

```mermaid
flowchart TB
    J["Journal<br/>append-only, immutable ids"]
    I["FTS5 index<br/>.local/memory.sqlite"]
    K["KnowledgeDB<br/>memory/knowledge/*.md"]
    B["Bounded files<br/>MEMORY.md, USER.md"]
    R["Report<br/>memory/dream/YYYY-MM-DD.md"]
    S["Published snapshot<br/>(server host)"]

    J -- "deterministic projection<br/>trama index build" --> I
    J -- "projection made by a model<br/>trama dream" --> K
    J -- "trama dream" --> B
    J -- "trama dream" --> R
    J & K -- "trama index publish" --> S
```

The Journal is the only source; only the dream is a non-deterministic projection.

### An entry

```mermaid
sequenceDiagram
    participant S as Session or routine
    participant CLI as trama journal add
    participant GH as PR of the entry
    participant G as trama validate --expect entry
    participant M as main

    S->>CLI: title + text
    CLI->>CLI: entries.check_new (id, at, window, key, fixes)
    CLI-->>S: memory/journal/YYYY/MM/DD/HHMM-slug.md
    S->>GH: one commit, one file
    GH->>G: BASE = current main, HEAD = PR
    G->>G: git diff BASE...HEAD, reads the Journal of BASE
    G-->>GH: accepts or refuses (exit 1)
    GH->>M: merge without human review
```

### A dream run

```mermaid
sequenceDiagram
    participant W as dream workflow
    participant P as context.prepare
    participant L as Model (OpenAICompatible)
    participant A as answer.parse
    participant AP as apply.apply
    participant G as trama validate --expect dream

    W->>P: oldest pending day
    P-->>W: Round (entries, context, notes, limits, prompt)
    W->>L: system = ENGINE, user = Round as JSON
    L-->>A: JSON with operations
    A->>A: SPEC rules (sources, numbers, limits, citations)
    alt refused
        A-->>L: list of problems (one new attempt)
    end
    A->>AP: Answer
    AP->>AP: checks that nothing changed since prepare
    AP->>AP: applies notes and bounded entries, closes the day, writes the report
    W->>G: BASE = main, HEAD = the run's commit
    G-->>W: accepts → push straight to main
```

Without an API key, an agent plays the `Model`: it reads `trama dream prepare`, writes the answer and hands it to `trama dream apply`.

### Recall and the server

```mermaid
sequenceDiagram
    participant W as deploy workflow
    participant F as trama index publish (server host)
    participant D as /data/snapshots
    participant C as MCP client
    participant SV as trama server

    W->>F: tar of the Journal + KnowledgeDB, commit, day, revision, sha256
    F->>F: checks the checksum, rebuilds the index, checks the revision
    F->>D: switches the active snapshot (atomic), keeps the previous one
    C->>SV: OAuth (GitHub, only the configured owner)
    C->>SV: query_memory(question, level, dates)
    SV->>D: searches the active snapshot
    SV-->>C: up to 4 passages with id, path and lines
```

Locally, `trama memory search` goes through `memory/recall.py`: `recall` uses the index when `current_index` matches the files' stamp, and otherwise reads the files; a search by day always reads the files.

## Technical invariants

1. **Only two kinds of write reach `main`:** an entry and a dream run. The gate (`journal/check.py`: `check`, `validate.py`: `check_dream`) reads git objects only through the `Repository`, never the working tree, and uses the `trama.toml` of `BASE` (`cli.py`: `validate` reads `CONFIG` from `base`). The caller runs the engine and the lock of `BASE`, never of `HEAD`.
2. **The model never writes files.** It answers with operations; `dream/answer.py` validates and `dream/apply.py` applies. `apply` computes everything first and writes at the end, so a refusal writes nothing.
3. **Index and snapshot are derived.** No state lives in them; the dream's state is the Journal layout. The index has the content revision and the metadata stamp (`memory/index.py`: `source_stamp`); an index that does not match is ignored (`current_index` → `None`).
4. **The core depends only on the standard library and `click`.** Whatever needs `mcp`/`fastmcp` stays in `server/`, imported lazily by `cli.py`.
5. **Nothing agent-specific in `src/`.** Time zone, window, model and prompt come from `trama.toml`; paths, the four context files and their limits belong to the format (`config.py`: `CONTEXT`).
6. **A change that breaks an existing repository or model answer is a new format:** bump `config.py`: `FORMAT` and give it a section in `SPEC.md`.
7. **External dependencies and the clock come in as parameters.** How to write that: see `CODESTYLE.md`, *Repository rules*, *Code*.
8. **Publishing is atomic and serialized:** under `fcntl.flock` on `/data/.publish.lock`, staging with `rename`, switching the link with `os.replace`; the previous snapshot stays for queries in progress (`server/snapshot.py`: `publish`). A query that sees the snapshot switch fails with `RECALL_FAILURE` (`server/query_tool.py`).
9. **Every recall SQLite opens in defensive mode** (`SQLITE_DBCONFIG_DEFENSIVE`, through `memory/sqlite.py`: `connect`) and the new index is verified (`integrity-check`, `quick_check`) before replacing the current one (`memory/index.py`: `_write_index`, `rebuild`).
10. **A path from a memory repository never leaves its root.** The Journal, the KnowledgeDB, the context files, the dream prompt and the dream report are opened through `paths.py`: `inside`, which refuses an absolute path, `..` and a symbolic link (`PathError`), and so are `trama.toml` (`config.py`: `load`) and the index under `.local/` (`memory/index.py`: `rebuild`, `current_index`). An index behind a link counts as missing, and recall reads the files.
11. **Secrets only through an environment variable whose name comes from configuration** (`dream.api_key_env`, `TRAMA_MCP_*`): the general rule is in `CODESTYLE.md`, *Principles*, *Security*.
