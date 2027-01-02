# Contributing to trama

Thanks for helping. This file says how a change gets in; [`CLAUDE.md`](CLAUDE.md) has the full rules, for people and coding agents alike, and [the official docs](https://sapphirina.ai/docs/trama/) say how the engine is used.

## Before you start

- [`SPEC.md`](SPEC.md) is the contract between the engine and a memory repository, and the source of truth. Read it before changing behavior. If a change contradicts the SPEC, either the SPEC changes in the same pull request or the change is wrong.
- For anything larger than a small fix, open an issue first, so we can agree on the approach before you write the code.
- A security problem goes through [`SECURITY.md`](SECURITY.md), never a public issue.

## Setup

Python 3.14 with [uv](https://docs.astral.sh/uv/), always through `uv`:

```bash
uv sync --locked
uv run ruff format --check && uv run ruff check && uv run ty check
uv run python -B -m pytest
```

CI runs exactly these four checks, plus a secret scan. A pull request is ready only when all of them pass.

## The invariants

These never break; a pull request that breaks one is not merged:

1. The Journal only grows: a correction is a new entry with `fixes`.
2. Ids never change.
3. Only a Journal entry or a dream run reaches the main branch of a memory repository, and the gate reads git objects only.
4. The model never writes files: it answers with operations that the code validates and applies.
5. The index and the snapshot are derived; no state lives in them.
6. The core depends only on the standard library and `click`; what needs `mcp` or `fastmcp` stays in `trama.server`.
7. Nothing specific to one agent or memory repository in `src/`.

A change that an existing memory repository or model answer could break is a **new format**: bump `FORMAT` in `src/trama/config.py` and describe it in the SPEC.

## Pull requests

- One topic per pull request, from a branch; nothing goes straight to `main`, which only takes squash merges with green checks.
- Every behavior in the SPEC has a test; a fixed bug gets a test that failed before the fix. Tests need no network and no real git unless that is what they test.
- Keep the READMEs under `src/trama/` up to date in the same pull request. If users would notice the change, say in the pull request what [the official docs](https://sapphirina.ai/docs/trama/) need.
- Add a line under **Unreleased** in [`CHANGELOG.md`](CHANGELOG.md) for anything a user of the engine would notice.
- Everything is in English: code, messages, docs, commits and pull requests.
- Commits and pull request titles follow [Conventional Commits](https://www.conventionalcommits.org/en/v1.0.0/), imperative, no final period: `feat(dream): …`, `fix: …`, `docs: …`.
- Say in the pull request if it changes `uv.lock`, since that changes what every user installs.
- Never put a key or token in the code, in `trama.toml` or in the tests: secrets come from an environment variable whose name is configured.

## License

By contributing, you agree that your contribution is licensed under the [Apache License 2.0](LICENSE), like the rest of the project. Everyone taking part follows the [Code of Conduct](CODE_OF_CONDUCT.md).
