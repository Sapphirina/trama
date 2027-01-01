# trama

The engine of an AI agent's long-term memory, kept in a git repository as Markdown. This repository is **one part**, not the agent: no one's identity, personality or memory lives here. The agent that uses this engine lives in its memory repository and pins a version of this one in `.trama-version`.

- [`SPEC.md`](SPEC.md): the contract between the engine and a memory repository. It is the source of truth.
- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md): modules, dependencies, flows and invariants.
- [`src/trama/journal/README.md`](src/trama/journal/README.md) and [`src/trama/dream/README.md`](src/trama/dream/README.md): the two subsystems in detail.

Read `SPEC.md` before changing behavior. If a change contradicts the SPEC, either the SPEC changes in the same PR or the change is wrong.

## Commands

```bash
uv sync --locked                                     # the dev group already brings the server extra
uv run ruff format --check && uv run ruff check && uv run ty check
uv run python -B -m pytest                           # the same command as CI
uv run trama --root <memory-repo> <command>          # run the engine against a checkout
```

Python 3.14, always through `uv`. No `pip` or `python` outside it. CI (`.github/workflows/ci.yml`) runs exactly the four checks above; a PR is ready only when all four are green.

## Map

| Path | Role |
| --- | --- |
| `cli.py` | The single entry point (`click`). No logic: reads arguments and calls the package. |
| `config.py` | Reads `trama.toml` into `Config`, `Policy`, `DreamSettings`; fixes the context files in `CONTEXT`. |
| `git.py` | `Repository`: reads commits through git objects only, for the gate. |
| `validate.py` | The gate for a dream run (`--expect dream`). |
| `knowledge.py` | KnowledgeDB notes. |
| `paths.py` | `inside`: a path under the root that is not absolute, has no `..` and crosses no symbolic link. |
| `journal/` | Entry format (`entries`), paths (`layout`), `add`, entry gate (`check`), closing the day (`compaction`), queries. |
| `dream/` | `context` (pending, prepare), `model` (OpenAI-compatible API), `answer` (parsing and rules), `apply`, `run`. |
| `memory/` | Recall: L2/L3 records, search, SQLite FTS5 index, status of the bounded files. |
| `server/` | MCP server (`query_memory`), OAuth through GitHub and atomic snapshot publishing. Depends on the `server` extra. |

Tests mirror `src/` in `tests/`. The `root`, `memory_root` and `dream_root` fixtures are in `tests/conftest.py`.

## Invariants that never break

1. **The Journal only grows.** Nothing edits or deletes an entry; a correction is a new entry with `fixes`. Closing a day copies byte for byte to the end of the day file.
2. **Ids never change.** Every citation is `journal:<id>` and survives closing.
3. **Only two kinds of write reach `main`:** an entry and a dream run. The gate runs with the code, the lock and the `trama.toml` of `BASE`, never of `HEAD`, and reads git objects only.
4. **The model never writes files.** It answers with operations; the code validates and applies them. An answer that breaks a rule is refused whole.
5. **Index and snapshot are derived.** No state lives in them; the dream's state is the Journal layout itself.
6. **The core depends only on the standard library and `click`.** Whatever needs `mcp`/`fastmcp` stays in `server/` and is imported lazily by the CLI.
7. **Nothing agent-specific in the code.** Time zone, model and prompt come from `trama.toml`. The four context files and their limits belong to the format (`config.CONTEXT`), not to configuration. Names of routines, people or files of a particular memory repository never enter `src/` (test fixtures may use them).

A change that an existing repository or model answer could break is a **new format**: bump `FORMAT` in `config.py` and give it a section in the SPEC.

## Conventions

- **Language:** everything in this repository is in English: code, docstrings, comments, user-facing messages (errors, refusals), the `SPEC.md`, READMEs, commits and PRs.
- **CLI output:** one-line JSON for machines; text only in `journal show`, and in `memory status` and `memory search` without `--json`. A refusal goes to stderr with exit code 1 (2 for an error in the call itself). Domain errors are subclasses of `ValueError`, which the CLI turns into a message.
- **Style:** `ruff` with a 100-character line, `ty` with no warnings. Dataclasses `frozen=True, slots=True`. External dependencies behind a `Protocol` (`Repository`, `Model`), so tests need no network or real git when that is not the subject.
- **Tests:** every behavior in the SPEC has a test. A fixed bug gets a test that failed before. The clock comes in as a parameter (in CLI tests, a `datetime` passed as click's `obj`), never a hidden `datetime.now()`; the command line cannot set it.
- **Commits:** Conventional Commits in English, imperative, no final period (`feat(dream): …`, `fix: …`, `docs: …`).

## Working

- Nothing straight to `main`: branch and PR. Use a git worktree of your own per task; other sessions use the main checkout at the same time.
- **Release:** a `vX.Y.Z` tag publishes the wheel, sdist, locked requirements with hashes and `SHA256SUMS`. The tag must match `version` in `pyproject.toml`: bump the version in a PR and create the tag after the merge. Never move or delete a tag.
- Changing `uv.lock` or the `uv_build` version changes what the consuming repository installs in CI and in the server's image; say so in the PR.
- The consuming repository only gets a new version when someone changes `.trama-version` there, by PR. When changing behavior the consumer uses (`trama validate`, `trama dream run`, `trama index publish`, the server's `TRAMA_MCP_*` variables), say in the PR what the consumer needs to adjust.
- Secrets only through an environment variable whose **name** comes from configuration (`dream.api_key_env`, `TRAMA_MCP_*`). Never a key in the code, in `trama.toml` or in the tests.

## Docs

- [`docs/GLOSSARY.md`](docs/GLOSSARY.md): the domain terms and their names in the code.
- [`docs/DOMAIN.md`](docs/DOMAIN.md): models, lifecycle and domain rules.
- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md): modules, dependencies, flows and technical invariants.
- [`docs/CODESTYLE.md`](docs/CODESTYLE.md): how code is written here; the rules beat habit.

Keep them up to date in the same PR that changes what they describe.
