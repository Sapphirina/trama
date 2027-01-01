# Changelog

Every change a user of the engine would notice, by release. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/spec/v2.0.0.html); while the version is `0.x`, a minor release may break compatibility, and says so here.

## Unreleased

### Changed

- **Breaking:** the MCP server's package is `trama.server` (was `trama.fly`), and its module `trama.fly.server` is now `trama.server.app`. The `trama server` and `trama index publish` commands are unchanged. Nothing in the code or the docs assumes Fly.io any more.

### Fixed

- The dream refuses an answer whose `summary` or `reason` holds an HTML comment or a `##` line, or whose `reason` spans lines. Such text could forge the report's header, and the gate then refused the round, so the day stayed pending night after night. The refusal goes back to the model, which gets its one new attempt.
- `trama.toml` and the index under `.local/` no longer go through a symbolic link: `trama index build` refuses one, and recall treats an index behind one as missing.

## 0.7.0 - 2027-01-01

The first public release.

### Added

- The Journal (`trama journal`): an append-only log of entries, closed into day files byte for byte.
- The dream (`trama dream`): a run that reads the Journal, asks an OpenAI-compatible model for operations and applies the ones that pass every rule.
- The gate (`trama validate --expect entry|dream`): checks each write to a memory repository's main branch, from git objects only.
- Recall (`trama memory search`, `trama index`): a SQLite FTS5 index over the KnowledgeDB (L2) and the Journal (L3).
- The MCP server (`trama server`), with the `server` extra: the `query_memory` tool behind a GitHub login for a single account, and atomic snapshot publication (`trama index publish`).
- Releases with the wheel, the sdist, locked requirements with hashes and `SHA256SUMS`.
