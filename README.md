# trama

trama keeps the long-term memory of an AI agent in a git repository, as Markdown. The contract between the engine and a memory repository is in [`SPEC.md`](SPEC.md).

- **Journal** (`trama journal`): the append-only log. See [`src/trama/journal/README.md`](src/trama/journal/README.md).
- **Dream** (`trama dream`): the run that learns from the Journal. See [`src/trama/dream/README.md`](src/trama/dream/README.md).
- **Gate** (`trama validate --expect entry|dream BASE HEAD`): checks every write to the main branch.
- **Search and index** (`trama memory search`, `trama index`) and the **MCP server** (`trama server`). See [`src/trama/server/README.md`](src/trama/server/README.md).

## Development

Python 3.14 with [uv](https://docs.astral.sh/uv/):

```bash
uv sync --locked
uv run ruff format --check && uv run ruff check && uv run ty check
uv run python -B -m pytest                 # the same command as CI
```

The MCP server needs the `server` extra (`uv sync --extra server`), which the `dev` group already includes. `uv run python -m trama` is the same as `uv run trama`. Without it, the rest of `trama` works with click alone.

## Releases

A `vX.Y.Z` tag on `main` publishes a release with the source code (`trama-vX.Y.Z-source.tar.gz`, without `.github/`), the wheel, the sdist, the dependencies locked by `uv.lock` with hashes (`requirements.txt` and `requirements-server.txt`, with the `server` extra) and `SHA256SUMS`. To install the wheel with the same versions as the lock:

```bash
uv pip install --require-hashes -r requirements-server.txt
uv pip install --no-deps trama-X.Y.Z-py3-none-any.whl
```

The tag must match `version` in `pyproject.toml`; to release, bump the version in a PR and create the tag after the merge:

```bash
git tag v0.7.0 && git push origin v0.7.0
```

## License

trama is released under the [Apache License 2.0](LICENSE). See [`NOTICE`](NOTICE) for the copyright notice.

## Contributing

See [`CONTRIBUTING.md`](CONTRIBUTING.md) and the [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md). To report a vulnerability, see [`SECURITY.md`](SECURITY.md). Changes are listed in [`CHANGELOG.md`](CHANGELOG.md).
