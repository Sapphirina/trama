# Code style

The general principles and the Python rules, then this repository's rules and the divergences of the current code. Where a repository rule and a general rule conflict, the general rule wins.

# Principles

The base for every language. Language sections add tools and idioms, win where they are more specific, and are the only place a language is named.

## Governing principles

They override everything below and in the language sections; between two of them, the first listed wins.

1. **Correct → Fast → Lean.** Correctness is never traded. Speed beats elegance: optimized code is welcome when measured and written per *For the AI that maintains it*. Lean is the least the reader must load (*Tokens vs. context*), not the fewest characters. Clear means clear to an AI, not pleasant to a human.
2. **One concern per change.** Behavior changes, refactors, and reformats go in separate commits. Anything beyond what the change needs is another change: no unrequested shims, flags, fallbacks, or edits outside the task.
3. **Simplicity.** An abstraction, layer, or option exists only when it pays for itself now. Use what the standard library or the project already has; inline a helper used once.
4. **The rules over the habit.** New code follows these rules even when the code around it doesn't; the gap is recorded under *Divergences from the current code* in `CODESTYLE.md`. Where the rules say nothing, match the code around it.

## Design

- **Composition over inheritance.** Inherit only for a real, stable is-a relationship.
- **SOLID as a guide, not a checklist.** Use it to name a design problem. Simplicity wins when they disagree: no interface with one implementation, no extension point for a change that hasn't come. The exception is the boundary: what touches the outside world has two implementations, the real one and the test fake.
- **Immutable by default.** Shared mutable state and mutation at a distance are bugs a reader of one slice can't see. Mutate explicitly, locally.
- **Fail loudly, handle at the edge.** No catch-all handlers, no defaults that hide a missing value. Errors propagate through the middle; the entry point (CLI, handler, job) turns them into a message that says what failed, why, and the next step.
- **A dependency costs more than a few lines.** Each one is supply-chain risk, upgrades, and code the reader can't see. Write the small thing yourself (a one-function package, a simple date parse); take a dependency only for what is hard to get right (crypto, protocols, complex formats).
- **Idiomatic code.** Write each language the way its community does; don't carry patterns over from another.
- **The public surface is behavior.** Exported names, APIs, serialized formats, flags, and config keys are contracts. Changing them breaks someone, even with every test green.
- **Code in English, never mixed.** Identifiers, comments, docstrings, and test names are English. Input and output are not code: what the program reads or writes may be in any language.

## For the AI that maintains it

Code is written, maintained, and reviewed mostly by LLMs. Write for a reader that sees a slice of the code and finds the rest by search.

- **Tokens vs. context.** The cost is what the reader must load to change something correctly, not the size of the file. Spend tokens where they save a lookup (full names, a short duplicate, a constraint comment); cut them where they add nothing the code doesn't already say.
- **Lean prose.** Docs, comments, and messages say each thing once, in the fewest words that leave no doubt.
- **Findable by search.** Searching a concept's `GLOSSARY.md` name lands where it lives. No name built at runtime; dispatch lists every case. No `Helper`, `Manager`, `Utils`: a name says what the thing is.
- **One term per concept,** the one in `GLOSSARY.md`, which gives each concept its English code name. A synonym hides half the code from a search.
- **Nothing implicit.** Behavior that depends on something not written where it happens (registration on import or by string, naming conventions, DI containers) is missed by the reader.
- **Explicit and local.** Full names, no clever one-liners. A function makes sense without the rest of the file; don't split a cohesive one into fragments the reader must reassemble.
- **Units that fit in context.** Group what changes together. The language section names the unit and when to split it.
- **Comments say what the code can't.** Constraints, external bugs, contracts with other systems, why the fast way was taken. A comment that restates the code wastes tokens. Notes to the reviewer go in the PR.
- **Ask the tool that knows.** Query the tool that owns the answer (history, dependencies, definitions, search) instead of scanning files into context. Generated files (lock files, snapshots, generated code) are never read whole. The language section lists its tools.

## Formatting

One standard per language, set by its language section (the canonical formatter, or a written guide where there is none) and enforced by a check locally and in CI. Formatting is never discussed in review.

## Clean code

- **Boy Scout Rule, within scope.** Improve only what the change touches, in its own commit before the change, in the same PR.
- **No dead code,** no commented-out code, no `TODO` without an issue.
- **Abstract what changes together.** Copies that change for the same reason become one; copies that change for different reasons stay apart. A short duplicate beats a jump to read.
- **Every name you use exists.** Check it in the code or the docs before using it.
- **Log to diagnose,** not to narrate.
- **Smells:** magic literals, boolean flags that fork a function. The language section sets the numeric limits (parameters, nesting, complexity) in its linter.

## Testing

Tests are a tool, not a goal. A test that earns its place stays.

- **Test what matters:** important business logic and known bugs. A bug that reached production gets a test that fails without the fix.
- **No test for its own sake:** no TDD by default, no coverage target.
- **Pin before refactoring.** Untested important logic gets a characterization test first.
- **Inject, don't mock.** Pass in what touches the outside world (network, disk, processes, clock, randomness) and give the test a fake. Needing a mock or a patch is a code smell: inject instead, as an object or a function parameter. The language section names what to avoid.
- **A test is fast, independent, repeatable, and asserts something real.** Slow tests are marked and out of the default run. A failing test is fixed in the code, never by weakening the test.
- **One way to know it's done:** the same deterministic checks locally and in CI.

## Performance

- **Fast by default.** Choose the right data structure and algorithm from the start; that is not premature optimization.
- **Measure what complicates.** An optimization that adds code or complexity needs a profile and a before/after benchmark, like for like, with both numbers in the PR.
- **Usual suspects:** N+1 queries, blocking I/O in async code, O(N²) on unbounded input, loading a whole stream, unsafe sharing across threads.

## Security

- **Don't trust input.** Validate everything at the boundary (type, shape, size, range). Never interpolate it into a shell command, SQL, or a CI workflow.
- **No secret anywhere** outside an environment variable named by config. It leaks through:
  - code, config, tests, and commit messages;
  - logs, error messages, and output;
  - dumps of headers, config, the environment, or a whole object.

  Redact in the logger; scan with `gitleaks` before committing and in CI; rotate a leaked secret, don't just delete it.
- **Personal data (PI/PII) with extra care.** Keep only what is needed. Never in logs, errors, fixtures, or commit messages; masked in output; never shared with a third party the task doesn't need.
- **Least privilege.** No permission wider than the task.

# Python

Python on top of *Principles*; this section wins where it is more specific. Follow the Zen of Python (`python -m this`); where it conflicts with the governing principles, they win.

## Toolchain

| Job | Tool | Command |
|---|---|---|
| Projects, dependencies, environments, Python versions | **uv** | `uv init`, `uv add`, `uv run`, `uv sync` |
| Formatting | **ruff** | `uv run ruff format` |
| Linting | **ruff** | `uv run ruff check` (`--fix` for safe autofixes) |
| Type checking | **ty** | `uv run ty check` |
| Tests | **pytest** | `uv run pytest` |
| Coverage | **pytest-cov** | `uv run pytest --cov=my_package --cov-report=term-missing` |
| Benchmarks | **pytest-benchmark** | `uv run pytest benchmarks/` |
| Micro-benchmarks | **timeit** (stdlib) | `uv run python -m timeit -s "<setup>" "<stmt>"` |
| Profiling | **cProfile**, **tracemalloc** (stdlib) | see *Performance* |

No overlapping tools (black, isort, flake8, pylint, mypy, pyright, pip-tools, poetry, pipenv, tox) unless the user asks.

### uv

- **New project:** `uv init --package --python <version> <name>` for an application or CLI (`src/` layout, console script), `uv init --lib --python <version> <name>` for a library. `--python` writes `requires-python` and `.python-version`; without it uv picks the newest interpreter and a later `uv python pin` to an older one fails.
- **Dependencies:** `uv add <pkg>`, `uv add --dev <pkg>`. Start with `uv add --dev ruff ty pytest pytest-cov`; add `pytest-benchmark` when needed. Never `pip install`, never hand-edit dependency lists.
- **Running:** `uv run <cmd>` inside the project environment. A one-off tool runs with `uvx <tool>` if it only reads files, `uv run --with <tool> <tool>` if it imports the project.
- **Lock file:** never read `uv.lock`. Ask uv: `uv tree`, `uv tree --package <pkg>`, `uv pip show <pkg>`, `uv lock --check`. Mark it `linguist-generated`.
- **Reproducible:** commit `uv.lock` and `.python-version`; CI uses `uv sync --locked`.
- **One config file:** `pyproject.toml` holds metadata and all tool config. No `setup.py`, `setup.cfg`, `requirements.txt`, or separate tool config files.
- **Not on this toolchain yet:** record it as a divergence. Until moved, `uvx ruff check` and `uvx ty check` still run as an extra check.

### ruff

`ruff format` is the formatting standard. New projects start from:

```toml
[tool.ruff]
line-length = 100

[tool.ruff.lint]
select = ["E", "W", "F", "I", "B", "UP", "SIM", "RUF", "C90", "PLR09", "PLR2004", "FBT"]

[tool.ruff.lint.mccabe]
max-complexity = 10

[tool.ruff.lint.pylint]
max-args = 5
```

The last four enforce the smells in *Principles*: `PLR2004` magic literals, `FBT` boolean flags, `PLR0913` parameters, `C90` and `PLR09` complexity. Nesting has no stable rule; complexity catches most of it. A narrower rule set in a repo is a divergence. `# noqa` only with a specific code and a comment saying why.

### ty

- `uv run ty check` passes with no new errors.
- Type every public function, method, and module-level constant; inside a function, only where inference isn't obvious.
- No `Any` where a precise type exists. `typing.cast` and `# type: ignore[<rule>]` only with a comment saying why the checker is wrong.

## Code

### Layout

```
my-project/
├── pyproject.toml
├── uv.lock
├── .python-version
├── src/my_package/
│   ├── __init__.py
│   ├── __main__.py        # thin; needed for `python -m my_package`
│   ├── cli.py             # thin entry point
│   ├── <domain_a>/        # one package per domain
│   └── <domain_b>.py
├── tests/                 # mirrors src/; shared fixtures in conftest.py
└── benchmarks/            # out of the default test run
```

- **`src/` layout,** so tests run against the installed package and catch packaging mistakes.
- **By domain, not by technical type:** `billing/`, `ingest/`, not `models/`, `services/`.
- **Thin entry points.** `cli.py`, `__main__.py`, and `if __name__ == "__main__":` parse input, build dependencies, call the package. Console scripts go in `[project.scripts]`.

### Modules

- **The module is the unit.** One concept per module; split when it holds two that change for different reasons. A few hundred lines is a signal, not a limit. A package groups the modules of one domain.
- **Small public surface.** Internal names start with `_`. `__init__.py` may re-export; no logic in it.
- **Nothing at import time:** no config reads, connections, network, or registration. Do it in a function the entry point calls.
- **Dispatch by `dict` or `match`,** never `getattr(obj, f"handle_{kind}")`.
- **Absolute imports,** no wildcards. Fix a cycle by moving shared types into a lower module, not with a function-level import. `if TYPE_CHECKING:` is fine for annotation-only imports.

### Idioms

- **Functions first.** A class only for real state with behavior on it; a class with `__init__` and one method is a function.
- **Model data:** `@dataclass(frozen=True, slots=True)` for values, `enum.Enum` or `Literal` for fixed choices, `TypedDict` for external dict data. Validate at the boundary with the project's validation library and pass typed objects inward, never raw dicts.
- **Inject, don't patch.** What touches the outside world comes in as a parameter: a function when it is one operation (`now: Callable[[], datetime]`), a small `Protocol` when it is an object with several. Tests pass a fake. Reaching for `unittest.mock` or `monkeypatch` is the smell: inject instead.
- **No mutable module state, no mutable default arguments** (`items: list[str] | None = None`). Read env and config once at the edge and pass values in.
- **Errors:** one base exception per package, specific subclasses where callers need to tell them apart. Chain with `raise ... from err`. No bare `except:`, no `except Exception` that swallows. The entry point catches the base and formats the message.
- **Resources:** `with` for anything that closes; `pathlib.Path`, not `os.path`.
- **Logging:** `logger = logging.getLogger(__name__)`; only entry points configure it. `print` only for CLI output.
- **Modern syntax** for the project's `requires-python` (`list[str]`, `X | None`, `match`); ruff `UP` applies it.
- **Comprehensions** for a simple map or filter; a loop when there are conditions or side effects. `enumerate`, `zip`, `itertools` over index arithmetic.
- **Docstrings** on the public API, Google style (`Args:`, `Returns:`, `Raises:`). They may restate the signature or link to the official docs. Types live in annotations, not in the docstring.

## Tests

- **pytest only,** no `unittest.TestCase`. Files `test_<module>.py`, functions `test_<behavior>`.
- Plain `assert`, fixtures, `@pytest.mark.parametrize`, `pytest.raises`, `tmp_path`.
- **Coverage** only to find an untested branch in important logic.
- **Markers** (`slow`, `integration`) registered in `[tool.pytest.ini_options]`; the default run stays fast.

## Performance

- **pytest-benchmark** for functions and code paths, in `benchmarks/`:

  ```python
  def test_parse_large_file(benchmark, large_input):
      assert benchmark(parse, large_input).ok
  ```

  `uv run pytest benchmarks/ --benchmark-autosave` before the change, `--benchmark-compare` after.
- **timeit** only to answer "is A or B faster" for a snippet.
- **cProfile** for time: `uv run python -m cProfile -o profile.out -m my_package ...`, then `uv run python -m pstats profile.out` (`sort cumtime`, `stats 20`). Its overhead skews tiny functions; it still finds the bottleneck. `-m my_package` needs `__main__.py`; otherwise pass a script path.
- **tracemalloc** for memory: snapshot before and after, `after.compare_to(before, "lineno")[:10]`.

## Checks

```bash
uv run ruff format --check && uv run ruff check && uv run ty check && uv run pytest
```

Plus `uv lock --check` when dependencies changed.

# Repository rules

Only what the sections above don't already say. Sources: `CLAUDE.md` (*Conventions*, *Invariants that never break*), `pyproject.toml`, `.github/workflows/ci.yml`, and patterns the code follows consistently.

## Language

- **Everything is in English:** code, docstrings, comments, `SPEC.md`, READMEs, every message a person reads (error and refusal texts, CLI help, `click` docstrings of commands, which become `--help`, the MCP tool's description and errors), commits and PRs. Source: `CLAUDE.md`, *Conventions*.
- **Test data is in English too, and uses neutral names** (fixtures, `tests/memory_tree.py`): a human user is John Doe, and is called "user"; `src/` never names an agent, a person or a file of a memory repository (see `docs/ARCHITECTURE.md`, *Technical invariants* 5).

## Errors and CLI output

- **Domain errors subclass `ValueError`**, one base per package, with subclasses where callers tell them apart: `ConfigError`; `PathError` (`paths.py`); `GitRefError` (`git.py`); `JournalError` (`journal/layout.py`), with `EntryError` and `CompactionError`; `GateError`; `DreamError` and `AnswerError`; `RecallError` (`memory/records.py`); `ServerError` (`server/errors.py`). `cli.py`: `_refusals` turns `ValueError` and `subprocess.CalledProcessError` into a `click.ClickException` (stderr, exit 1). A problem with the call itself is `click.UsageError` or `click.BadParameter` (exit 2). Source: `CLAUDE.md`, *Conventions*.
- **Every command goes through `_refusals`,** the server's included, so a domain error never leaves as a traceback. A refusal a command can raise has a test through the CLI: exit code 1 and the message on stderr (`tests/server/test_app.py`, `tests/dream/test_run.py`).
- **`AnswerError` carries every problem** (`problems: list[str]`), so a retry can fix them all at once; checks collect problems instead of stopping at the first.
- **Machine output is JSON on one line** through `cli.py`: `_emit` (`ensure_ascii=False`); text only for `journal show`, and for `memory status` and `memory search` without `--json`.

## Code

- **Every dataclass is `@dataclass(frozen=True, slots=True)`**, including the ones that are not plain values (`Applied`, `Round`, `GitRepository`, `OpenAICompatible`). Source: `CLAUDE.md`, *Conventions*.
- **The outside world behind a `Protocol` or an injected function:** `git.py`: `Repository` (fake in the gate tests), `dream/model.py`: `Model` and `OpenAICompatible.post`, `server/app.py`: `create_server(…, transport)` (the HTTP to GitHub), `server/query_tool.py`: `memory_search_tool(root, current=…)`. New external access follows the same shape.
- **The environment is read at two edges only** (`cli.py`: `dream_run`; `server/app.py`: `serve`) and comes in as `environ: Mapping[str, str]`: `OpenAICompatible.from_settings`, `read_settings` → `ServerSettings`. Tests pass a dict.
- **A round's JSON comes back only through `dream/context.py`: `read_round`,** which requires a key that the code later indexes (`"limit" in row`, not `row.get("limit")`) and checks `format` and the context files against `FORMAT` and `config.CONTEXT`, not only their types.
- **The clock is a parameter** (`now: datetime`); the only `datetime.now` is in `cli.py`: `Settings.now_in`. Tests fix the clock by passing a `datetime` as click's `obj`; no option sets it, so the command line cannot move the gate's window. Source: `CLAUDE.md`, *Conventions*.
- **Fixed paths are module constants, relative to the memory root:** `JOURNAL`, `KNOWLEDGE`, `DREAMS`, `DATABASE` as `Path`; repository paths inside the code are POSIX strings (`memory/journal/…`), built from them with `.as_posix()`.
- **A function-level import exists only in `cli.py`, for `server/`,** with a comment saying why (the reason is `docs/ARCHITECTURE.md`, *Technical invariants* 4).
- **Python 3.14 syntax:** `type X = …`, PEP 695 generics (`_refusals[**P]`), `except A, B:` without parentheses (PEP 758).
- **ruff also checks docstrings** (`D`, Google convention) in `src/`; `tests/` is out of it, and `D107` is off (the class docstring covers `__init__`).
- **`ty check` with no warnings,** not just no new errors. Source: `CLAUDE.md`, *Conventions*; CI.

## Tests

- **Every behavior in `SPEC.md` has a test.** Source: `CLAUDE.md`, *Conventions*.
- **Run as CI does:** `uv run python -B -m pytest`; `pythonpath = ["tests"]`, so test support modules (`tests/memory_tree.py`) import by bare name.
- **Fixtures:** `root` (a root with the tests' `trama.toml` and an empty Journal), `memory_root` (bounded files, one note, one day file) and `dream_root` (a git repository with entry files to dream) in `tests/conftest.py`; `configure(root)` in `tests/trama_toml.py` writes the tests' `trama.toml`, and `tests/memory_tree.py` and `tests/dream_tree.py` build the trees.
- **Test names are English sentences of the behavior** (`test_ids_survive_the_compaction`); the data inside them is in English too, except where a test is about non-ASCII text (accents, `slugify`).
- **Gate tests use a fake `Repository`,** not a real git, unless git itself is the subject.
- **`inline-snapshot`** is available for expected outputs.

# Divergences from the current code

Found by checking the rules above against the code: `ruff check` with the Python rules and limits (now in `pyproject.toml`), `rg` for `monkeypatch`, `unittest`, `os.environ`, `datetime.now`, function-level imports, `dataclass(` without `slots`, and the imports against the docs. `#` is the order to run the groups in.

| # | Group | Rule | What the code does | Where |
| --- | --- | --- | --- | --- |
| 1 | test(memory): cover the refusal of an SQLite without defensive mode | A refusal a command can raise has a test through the CLI (*Repository rules*, *Errors and CLI output*); inject, don't patch (*Python*, *Idioms*) | `connect` raises `RecallError` when `sqlite3` lacks `SQLITE_DBCONFIG_DEFENSIVE`, and no test reaches the branch: the check reads the `sqlite3` module directly, so only a patch could simulate it | `src/trama/memory/sqlite.py`: `connect` |
| 2 | fix(memory): refuse an SQLite without FTS5 in `trama index build` (behavior) | A domain error never leaves as a traceback (*Repository rules*, *Errors and CLI output*) | `_write_index` lets `sqlite3.OperationalError` (`no such module: fts5`) escape, while the search over the files turns it into `RecallError` (`memory/search.py`: `_rank`) | `src/trama/memory/index.py`: `_write_index` |
| 3 | test: freeze `FakeRepository` and move imports to the top | Every dataclass is `@dataclass(frozen=True, slots=True)` (*Repository rules*, *Code*) | `FakeRepository` is a bare `@dataclass` | `tests/journal/test_check.py`: `FakeRepository` |
| 3 | test: freeze `FakeRepository` and move imports to the top | No function-level import (*Python*, *Idioms*; *Repository rules*, *Code*) | `from datetime import date` inside `dream`; `import shutil` inside a test | `tests/test_validate.py:80`, `tests/memory/test_recall.py:68` |
