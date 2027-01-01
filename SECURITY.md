# Security policy

## Supported versions

Only the latest release gets security fixes.

## Reporting a vulnerability

Report it privately through GitHub's [private vulnerability reporting](../../security/advisories/new), not in a public issue. Include the version, what you did, what happened, and, if you can, a minimal memory repository or `trama.toml` that reproduces it.

You get an answer within seven days. Once a fix is released, the advisory is published with credit to the reporter, unless they ask otherwise.

## Scope

In scope, among others:

- the gate (`trama validate`) letting a write other than a Journal entry or a dream run reach the main branch;
- a read or a write outside the memory repository's root;
- the dream sending the model's API key, or the memory, anywhere but the configured `base_url`;
- the MCP server (`trama server`) serving the memory to anyone but the configured GitHub account, or leaking it in errors or logs;
- a snapshot package that escapes the volume or replaces a newer snapshot.

Out of scope: what the configured model does with the memory it receives, and the security of the host that runs the server.
