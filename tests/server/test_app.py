"""Exercise discovery, PKCE, login, and the read-only HTTP tool with a fake GitHub."""

import base64
import hashlib
import re
import secrets
from dataclasses import dataclass
from http import HTTPStatus
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from click.testing import CliRunner
from cryptography.fernet import Fernet
from fastmcp import FastMCP
from starlette.testclient import TestClient

from trama.cli import main
from trama.journal.layout import JOURNAL
from trama.knowledge import KNOWLEDGE
from trama.memory.index import DATABASE, rebuild
from trama.server.app import (
    CHATGPT_REDIRECT,
    GITHUB_USER,
    create_server,
    read_settings,
)
from trama.server.errors import ServerError

BASE = "https://agent.example"
RESOURCE = f"{BASE}/mcp"
OPENCODE_CALLBACK = "http://127.0.0.1:19876/callback"
CLAUDE_CODE_CALLBACK = "http://localhost:19878/callback"
VERIFIER = "a" * 52
CHALLENGE = (
    base64.urlsafe_b64encode(hashlib.sha256(VERIFIER.encode()).digest()).decode().rstrip("=")
)


@dataclass(frozen=True, slots=True)
class Server:
    """A published snapshot, the server's environment and a fake GitHub behind a transport."""

    volume: Path
    environ: dict[str, str]
    tokens: dict[str, str]
    transport: httpx.MockTransport


@pytest.fixture
def server(tmp_path: Path) -> Server:
    active = tmp_path / "active"
    for path, content in (
        (KNOWLEDGE / "lighthouse.md", "# Bench\n\nLilac lighthouse on the bench.\n"),
        (JOURNAL / "2026/12/2026-12-05.md", "## Opening\n\nBlue lighthouse in the Journal.\n"),
    ):
        file = active / path
        file.parent.mkdir(parents=True)
        file.write_text(content, encoding="utf-8")
    rebuild(active)
    environ = {
        "TRAMA_MCP_RESOURCE": RESOURCE,
        "TRAMA_MCP_GITHUB_OWNER_ID": "1234",
        "TRAMA_MCP_GITHUB_CLIENT_ID": "fake-client-id",
        "TRAMA_MCP_GITHUB_CLIENT_SECRET": "fake-client-secret",
        "TRAMA_MCP_OAUTH_SIGNING_KEY": secrets.token_hex(32),
        "TRAMA_MCP_OAUTH_STORAGE_KEY": Fernet.generate_key().decode(),
        "TRAMA_MCP_CHATGPT_REDIRECT_URI": CHATGPT_REDIRECT,
        "TRAMA_MCP_OPENCODE_REDIRECT_URI": OPENCODE_CALLBACK,
        "TRAMA_MCP_CLAUDE_CODE_REDIRECT_URI": CLAUDE_CODE_CALLBACK,
    }
    tokens = {"owner": "owner-github-token", "other": "other-github-token"}

    def exchange(request: httpx.Request) -> httpx.Response:
        form = parse_qs(request.content.decode())
        assert form["client_secret"] == ["fake-client-secret"]
        assert form["code_verifier"]
        return httpx.Response(
            200, json={"access_token": tokens[form["code"][0]], "token_type": "bearer"}
        )

    def github_profile(request: httpx.Request) -> httpx.Response:
        token = request.headers["Authorization"].removeprefix("Bearer ")
        if token == tokens["owner"]:
            return httpx.Response(200, json={"id": 1234, "login": "new-name"})
        if token == tokens["other"]:
            return httpx.Response(200, json={"id": 5678, "login": "old-name"})
        return httpx.Response(401)

    def github(request: httpx.Request) -> httpx.Response:
        if str(request.url) == "https://github.com/login/oauth/access_token":
            return exchange(request)
        assert str(request.url) == GITHUB_USER
        return github_profile(request)

    return Server(tmp_path, environ, tokens, httpx.MockTransport(github))


def create(server: Server) -> FastMCP:
    return create_server(read_settings(server.environ), server.volume, server.transport)


def client_for(server: Server) -> TestClient:
    app = create(server).http_app(path="/mcp", stateless_http=True, json_response=True)
    return TestClient(app, base_url=BASE, follow_redirects=False)


def rpc(client: TestClient, method: str, token: str | None = None, **params: object):
    headers = {"accept": "application/json, text/event-stream"}
    if token is not None:
        headers["authorization"] = f"Bearer {token}"
    return client.post(
        "/mcp",
        headers=headers,
        json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
    )


def register_client(client: TestClient, redirect_uri: str) -> httpx.Response:
    return client.post(
        "/register",
        json={
            "redirect_uris": [redirect_uri],
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
            "token_endpoint_auth_method": "none",
        },
    )


def login(
    client: TestClient,
    github_code: str,
    verifier: str = VERIFIER,
    *,
    redirect_uri: str = CHATGPT_REDIRECT,
) -> httpx.Response:
    registration = register_client(client, redirect_uri)
    assert registration.status_code == HTTPStatus.CREATED, registration.text
    client_id = registration.json()["client_id"]
    authorize = client.get(
        "/authorize",
        params={
            "client_id": client_id,
            "response_type": "code",
            "redirect_uri": redirect_uri,
            "resource": RESOURCE,
            "code_challenge": CHALLENGE,
            "code_challenge_method": "S256",
            "state": "mcp-client-state",
        },
    )
    assert authorize.is_redirect, authorize.text
    consent = client.get(authorize.headers["location"])
    csrf = re.search(r'name="csrf_token" value="([^"]+)"', consent.text)
    assert csrf is not None
    txn = parse_qs(consent.url.query.decode())["txn_id"][0]
    approve = client.post(
        "/consent",
        data={
            "txn_id": txn,
            "csrf_token": csrf.group(1),
            "action": "approve",
        },
    )
    git_url = urlsplit(approve.headers["location"])
    assert git_url.hostname == "github.com"
    git_params = parse_qs(git_url.query, keep_blank_values=True)
    assert git_params["redirect_uri"] == [f"{BASE}/auth/callback"]
    assert git_params["scope"] == [""]
    assert "resource" not in git_params
    callback = client.get(
        "/auth/callback", params={"state": git_params["state"][0], "code": github_code}
    )
    assert callback.is_redirect, callback.text
    redirected = urlsplit(callback.headers["location"])
    assert redirected._replace(query="").geturl() == redirect_uri
    received = parse_qs(redirected.query)
    assert received["state"] == ["mcp-client-state"]
    return client.post(
        "/token",
        data={
            "grant_type": "authorization_code",
            "client_id": client_id,
            "code": received["code"][0],
            "code_verifier": verifier,
            "redirect_uri": redirect_uri,
        },
    )


@pytest.mark.parametrize(
    "redirect_uri", [CHATGPT_REDIRECT, OPENCODE_CALLBACK, CLAUDE_CODE_CALLBACK]
)
def test_owner_can_query_fts5_after_restart(server: Server, redirect_uri: str) -> None:
    database = server.volume / "active" / DATABASE
    before = database.read_bytes()
    with client_for(server) as client:
        assert client.get("/healthz").status_code == HTTPStatus.OK
        assert client.get("/readyz").status_code == HTTPStatus.OK
        anonymous = rpc(client, "tools/list")
        assert anonymous.status_code == HTTPStatus.UNAUTHORIZED
        assert "resource_metadata" in anonymous.headers["www-authenticate"]
        assert rpc(client, "tools/call", name="query_memory").status_code == HTTPStatus.UNAUTHORIZED
        discovery = client.get("/.well-known/oauth-protected-resource/mcp").json()
        assert discovery["resource"] == RESOURCE
        assert discovery["authorization_servers"] == [BASE + "/"]
        metadata = client.get("/.well-known/oauth-authorization-server").json()
        assert metadata["code_challenge_methods_supported"] == ["S256"]

        token = login(client, "owner", redirect_uri=redirect_uri)
        assert token.status_code == HTTPStatus.OK, token.text
        access_token = token.json()["access_token"]

    with client_for(server) as client:
        tools = rpc(client, "tools/list", access_token).json()["result"]["tools"]
        assert [tool["name"] for tool in tools] == ["query_memory"]
        assert tools[0]["annotations"]["readOnlyHint"] is True
        result = rpc(
            client,
            "tools/call",
            access_token,
            name="query_memory",
            arguments={"question": "Lighthouse", "level": "L3", "require_index": True},
        ).json()["result"]["structuredContent"]
        assert result["backend"] == "sqlite_fts5_persistent"
        assert result["index_revision"]
        assert "Blue lighthouse" in result["hits"][0]["text"]
        assert database.read_bytes() == before
        assert (
            rpc(client, "tools/list", "owner-github-token").status_code == HTTPStatus.UNAUTHORIZED
        )


@pytest.mark.parametrize(
    "redirect_uri", [CHATGPT_REDIRECT, OPENCODE_CALLBACK, CLAUDE_CODE_CALLBACK]
)
def test_other_github_account_gets_no_mcp_token(server: Server, redirect_uri: str) -> None:
    with client_for(server) as client:
        response = login(client, "other", redirect_uri=redirect_uri)
        assert response.status_code == HTTPStatus.UNAUTHORIZED, response.text
        assert response.json()["error"] == "invalid_grant"
        assert "access_token" not in response.json()


@pytest.mark.parametrize(
    "redirect_uri",
    [
        "http://127.0.0.1:49659/callback",
        "http://127.0.0.1:19876/other",
        "http://localhost:19876/callback",
        "http://localhost:51001/callback",
        "http://127.0.0.1:19878/callback",
        "https://example.com/callback",
    ],
)
def test_registration_rejects_unlisted_callbacks(server: Server, redirect_uri: str) -> None:
    with client_for(server) as client:
        response = register_client(client, redirect_uri)
        assert response.status_code == HTTPStatus.BAD_REQUEST
        assert response.json()["error"] == "invalid_redirect_uri"


@pytest.mark.parametrize("opencode_callback", [None, "http://127.0.0.1:19877/callback"])
def test_opencode_callback_is_configurable(
    server: Server,
    opencode_callback: str | None,
) -> None:
    if opencode_callback is None:
        del server.environ["TRAMA_MCP_OPENCODE_REDIRECT_URI"]
    else:
        server.environ["TRAMA_MCP_OPENCODE_REDIRECT_URI"] = opencode_callback

    with client_for(server) as client:
        assert register_client(client, CHATGPT_REDIRECT).status_code == HTTPStatus.CREATED
        assert register_client(client, OPENCODE_CALLBACK).status_code == HTTPStatus.BAD_REQUEST
        if opencode_callback is not None:
            assert register_client(client, opencode_callback).status_code == HTTPStatus.CREATED


@pytest.mark.parametrize(
    "opencode_callback",
    [
        "https://example.com/callback",
        "http://127.0.0.1:*/callback",
        "http://127.0.0.1:65536/callback",
        "http://127.0.0.1:19876/callback?extra=1",
    ],
)
def test_invalid_opencode_callback_configuration_fails_closed(
    server: Server,
    opencode_callback: str,
) -> None:
    server.environ["TRAMA_MCP_OPENCODE_REDIRECT_URI"] = opencode_callback
    with pytest.raises(ServerError, match="TRAMA_MCP_OPENCODE_REDIRECT_URI"):
        create(server)


@pytest.mark.parametrize(
    "claude_code_callback",
    [
        "http://127.0.0.1:19878/callback",
        "http://localhost:*/callback",
        "http://localhost:65536/callback",
        "https://localhost:19878/callback",
    ],
)
def test_invalid_claude_code_callback_configuration_fails_closed(
    server: Server,
    claude_code_callback: str,
) -> None:
    server.environ["TRAMA_MCP_CLAUDE_CODE_REDIRECT_URI"] = claude_code_callback
    with pytest.raises(ServerError, match="TRAMA_MCP_CLAUDE_CODE_REDIRECT_URI"):
        create(server)


def test_claude_code_callback_is_optional(server: Server) -> None:
    del server.environ["TRAMA_MCP_CLAUDE_CODE_REDIRECT_URI"]
    with client_for(server) as client:
        assert register_client(client, CHATGPT_REDIRECT).status_code == HTTPStatus.CREATED
        assert register_client(client, CLAUDE_CODE_CALLBACK).status_code == HTTPStatus.BAD_REQUEST


def test_revoked_github_token_fails_closed(server: Server) -> None:
    with client_for(server) as client:
        response = login(client, "owner")
        assert response.status_code == HTTPStatus.OK, response.text
        token = response.json()["access_token"]
        server.tokens["owner"] = "revoked"
        assert rpc(client, "tools/list", token).status_code == HTTPStatus.UNAUTHORIZED


def test_wrong_pkce_verifier_gets_no_mcp_token(
    server: Server,
) -> None:
    with client_for(server) as client:
        response = login(client, "owner", verifier="b" * 52)
        assert response.status_code >= HTTPStatus.BAD_REQUEST
        assert response.json()["error"] == "invalid_grant"
        assert "access_token" not in response.json()


@pytest.mark.parametrize(
    ("name", "value", "message"),
    [
        ("TRAMA_MCP_GITHUB_CLIENT_ID", None, "TRAMA_MCP_GITHUB_CLIENT_ID is missing"),
        ("TRAMA_MCP_OAUTH_SIGNING_KEY", "  ", "TRAMA_MCP_OAUTH_SIGNING_KEY is missing"),
        ("TRAMA_MCP_OAUTH_SIGNING_KEY", "test-signing-key", "at least 32 random bytes"),
        ("TRAMA_MCP_OAUTH_SIGNING_KEY", "a" * 64, "at least 32 random bytes"),
        ("TRAMA_MCP_GITHUB_OWNER_ID", "owner", "numeric id of a GitHub account"),
        ("TRAMA_MCP_GITHUB_OWNER_ID", "0", "numeric id of a GitHub account"),
        ("TRAMA_MCP_RESOURCE", "http://agent.example/mcp", "external HTTPS URL"),
    ],
)
def test_a_missing_or_wrong_setting_is_refused(
    server: Server, name: str, value: str | None, message: str
) -> None:
    if value is None:
        del server.environ[name]
    else:
        server.environ[name] = value
    with pytest.raises(ServerError, match=message):
        create(server)


def test_cli_refuses_a_missing_variable_with_a_message() -> None:
    names = ("TRAMA_MCP_RESOURCE", "TRAMA_MCP_GITHUB_OWNER_ID", "TRAMA_MCP_GITHUB_CLIENT_ID")
    result = CliRunner(env=dict.fromkeys(names)).invoke(main, ["server"])
    assert result.exit_code == 1
    assert "is missing" in result.stderr
    assert not isinstance(result.exception, ServerError)
