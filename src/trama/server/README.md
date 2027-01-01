# MCP server

This package, `trama.server`, serves memory recall to MCP clients (ChatGPT, OpenCode, Claude Code) from a machine without the repository: it only receives published snapshots. The contract is in [`SPEC.md`](../../../SPEC.md), section *The server*. It depends on the `server` extra (`trama[server]`); the rest of `trama` imports nothing from here.

- `app.py`: the FastMCP app, OAuth and the health routes.
- `query_tool.py`: the `query_memory` tool.
- `snapshot.py`: `trama index publish`, which receives a package and switches the active snapshot.
- `errors.py`: `ServerError`, the refusal of a snapshot or of a `TRAMA_MCP_*` variable.

## The volume

Everything the machine keeps lives in `/data`:

```
/data/active               symbolic link to the active snapshot
/data/snapshots/<day>-<commit>-<suffix>/
    memory/knowledge/…     the package's notes
    memory/journal/…       the package's Journal
    .local/memory.sqlite   the index rebuilt on the machine
    publication.json       the receipt: commit, day, index_revision
/data/oauth/               the OAuth state, encrypted with Fernet
/data/.publish.lock        the publish lock
```

Publish hands the snapshots to the `trama` group with read-only permissions (`0750` on directories, `0640` on files), so the host needs that group. Run the server as a user in it, which can then read the snapshots and write only to `/data/oauth`. This repository ships no image: building one is the memory repository's job.

## Publishing a snapshot

```console
$ trama index publish /tmp/trama-snapshot-<n>-<n>.tar.gz <commit> <YYYY-MM-DD> <revision> <sha256>
{"commit": "…", "day": "…", "index_revision": "…"}
```

The caller is the memory repository's workflow, which uploads the package to `/tmp` and runs the command through a remote shell on the host, such as SSH. Publish:

1. accepts only a package in `/tmp` named `trama-snapshot-<n>-<n>.tar.gz`, and deletes it at the end, whether it succeeds or not;
2. checks the package's SHA-256 and size (up to 64 MiB, compressed and extracted, and up to 10,000 paths);
3. extracts only Markdown from `memory/knowledge/` and `memory/journal/`, with no absolute paths, `..`, links or special files;
4. rebuilds the index and requires its revision to be the requested `revision`, with L2 and L3 records;
5. switches `/data/active` with an atomic `os.replace`, under the lock;
6. deletes the old snapshots, except the new one and the one that was active, which a query may still be reading.

It refuses a day earlier than the published one, and another commit for the same day. Publishing the same commit and revision again returns the current receipt and does nothing. A redone run (`--again`) of a day already published produces another commit, and is therefore refused: the next day's publish is what fixes it on the server.

## The tool

`query_memory` is read-only (`readOnlyHint`). Its parameters:

| Parameter | Use |
| --- | --- |
| `question` | The search text, required. |
| `level` | `L2` (KnowledgeDB) or `L3` (Journal). Without it, searches both. |
| `annotation_dates` | Dates of Journal entries. Reads the snapshot's files, because the index has no dates. |
| `require_index` | Fails instead of reading the files; does not combine with `annotation_dates`. |

The answer carries `status` (`OK` or `NO_EVIDENCE`), `backend` (`sqlite_fts5_persistent` or `markdown_fallback`), `index_revision` and up to four passages with id, level, path, lines and text. If the active snapshot switches in the middle of a query, the query fails with `RECALL_FAILURE` and asks for another attempt, instead of mixing two snapshots.

## Routes

The server listens on `0.0.0.0:8080`, over stateless Streamable HTTP with JSON responses:

- `/mcp`: the MCP endpoint, behind OAuth.
- `/healthz`: `ok` when the process is up.
- `/readyz`: `ready` only when there is an active snapshot with a valid index; otherwise, 503.
- `/auth/callback` and the other FastMCP OAuth routes.

## Login

The server is a FastMCP OAuth proxy in front of a **GitHub OAuth App** with no scopes at all: it only reads the account's public identity. Only one account may sign in, the one in `TRAMA_MCP_GITHUB_OWNER_ID`. The id is checked on GitHub when the token is issued and again on every call. The MCP token lasts 24 hours; a GitHub OAuth App returns no refresh token, so the client asks for a new login when it expires.

In the GitHub OAuth App, the Authorization callback URL is `https://<host>/auth/callback`.

### Environment variables

All of them are read at startup. A required one that is missing, empty or malformed keeps the server from starting. The secret ones go in as platform secrets, never in the code or the image.

| Variable | Required | Value |
| --- | --- | --- |
| `TRAMA_MCP_RESOURCE` | yes | The external MCP URL: `https://<host>/mcp`, with no port, query or fragment. |
| `TRAMA_MCP_GITHUB_OWNER_ID` | yes | The numeric id of the GitHub account allowed to sign in (`gh api users/<login> --jq .id`). |
| `TRAMA_MCP_GITHUB_CLIENT_ID` | yes | The GitHub OAuth App's client id. |
| `TRAMA_MCP_GITHUB_CLIENT_SECRET` | yes, secret | The GitHub OAuth App's client secret. |
| `TRAMA_MCP_OAUTH_SIGNING_KEY` | yes, secret | The key that signs the MCP tokens: at least 32 random bytes, from `openssl rand -hex 32`. The server refuses a shorter or hand-typed key. |
| `TRAMA_MCP_OAUTH_STORAGE_KEY` | yes, secret | A Fernet key, which encrypts `/data/oauth`. |
| `TRAMA_MCP_CHATGPT_REDIRECT_URI` | no | The exact callback of the ChatGPT connector. Default: `https://chatgpt.com/connector_platform_oauth_redirect`; also accepts `https://chatgpt.com/connector/oauth/<id>`. |
| `TRAMA_MCP_OPENCODE_REDIRECT_URI` | no | `http://127.0.0.1:<port>/callback`, the OpenCode client's fixed port. |
| `TRAMA_MCP_CLAUDE_CODE_REDIRECT_URI` | no | `http://localhost:<port>/callback`. Claude Code picks a random port by default; pin it in the client (`oauth.callbackPort`). |

Without the last two, only ChatGPT can complete the login. Callbacks are compared exactly: no wildcard is accepted.

A Fernet key comes from:

```bash
uv run --no-project --with cryptography python -c \
  'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())'
```

Changing `TRAMA_MCP_OAUTH_STORAGE_KEY` invalidates the state kept in `/data/oauth`, and the clients need to register and sign in again.
