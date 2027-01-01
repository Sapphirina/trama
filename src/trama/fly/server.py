"""Serve the published memory snapshot behind a single-owner GitHub login."""

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

import anyio
import httpx
from authlib.integrations.httpx_client import AsyncOAuth2Client
from cryptography.fernet import Fernet
from fastmcp import FastMCP
from fastmcp.server.auth import AccessToken, TokenVerifier
from fastmcp.server.auth.oauth_proxy import OAuthProxy
from key_value.aio.stores.filetree import FileTreeStore
from key_value.aio.wrappers.encryption import FernetEncryptionWrapper
from mcp.server.auth.provider import TokenError
from starlette.requests import Request
from starlette.responses import PlainTextResponse

from trama.fly.errors import ServerError
from trama.fly.query_tool import QUERY_ANNOTATIONS, TOOL, memory_search_tool
from trama.memory.index import current_index

VOLUME = Path("/data")
CHATGPT_REDIRECT = "https://chatgpt.com/connector_platform_oauth_redirect"
GITHUB_USER = "https://api.github.com/user"
MAX_PORT = 65535


class GitHubOwner(TokenVerifier):
    """Accept a GitHub token only for the configured numeric account ID."""

    def __init__(self, owner_id: int, transport: httpx.AsyncBaseTransport | None = None) -> None:
        if owner_id <= 0:
            raise ServerError(
                "TRAMA_MCP_GITHUB_OWNER_ID must be the numeric id of a GitHub account"
            )
        super().__init__()
        self.owner_id = owner_id
        self.transport = transport

    async def verify_token(self, token: str) -> AccessToken | None:
        """Resolve the current identity with GitHub using only public profile access."""
        try:
            async with httpx.AsyncClient(timeout=5, transport=self.transport) as client:
                response = await client.get(
                    GITHUB_USER,
                    headers={
                        "Authorization": f"Bearer {token}",
                        "Accept": "application/vnd.github+json",
                        "X-GitHub-Api-Version": "2022-11-28",
                    },
                )
                response.raise_for_status()
                identity = response.json()
        except httpx.HTTPError, ValueError:
            return None
        if not isinstance(identity, dict):
            return None
        user_id = identity.get("id")
        if type(user_id) is not int or user_id != self.owner_id:
            return None
        return AccessToken(
            token=token, client_id=str(user_id), scopes=[], claims={"sub": str(user_id)}
        )


class GitHubOwnerOAuth(OAuthProxy):
    """Check the owner at token issuance and again on each authenticated request."""

    def __init__(
        self,
        *,
        owner: GitHubOwner,
        settings: ServerSettings,
        storage: FernetEncryptionWrapper,
    ) -> None:
        super().__init__(
            upstream_authorization_endpoint="https://github.com/login/oauth/authorize",
            upstream_token_endpoint="https://github.com/login/oauth/access_token",
            upstream_client_id=settings.client_id,
            upstream_client_secret=settings.client_secret,
            token_endpoint_auth_method="client_secret_post",
            token_verifier=owner,
            base_url=settings.base_url,
            allowed_client_redirect_uris=list(settings.redirect_uris),
            client_storage=storage,
            jwt_signing_key=settings.signing_key,
            # GitHub public identity needs no scope. FastMCP binds its own token to /mcp.
            extra_authorize_params={"scope": ""},
            forward_resource=False,
            fastmcp_access_token_expiry_seconds=24 * 60 * 60,
        )
        self.owner = owner
        self.settings = settings

    def _create_upstream_oauth_client(self) -> AsyncOAuth2Client:
        """FastMCP's client for the token exchange, over the owner's transport."""
        if self.owner.transport is None:
            return super()._create_upstream_oauth_client()
        return AsyncOAuth2Client(
            client_id=self.settings.client_id,
            client_secret=self.settings.client_secret,
            token_endpoint_auth_method="client_secret_post",
            transport=self.owner.transport,
        )

    async def _extract_upstream_claims(self, idp_tokens: dict[str, object]) -> dict[str, str]:
        access_token = idp_tokens.get("access_token")
        if not isinstance(access_token, str) or await self.owner.verify_token(access_token) is None:
            raise TokenError("invalid_grant", "GitHub account is not authorized")
        return {"sub": str(self.owner.owner_id)}


@dataclass(frozen=True, slots=True)
class ServerSettings:
    """What the server reads from its environment, once, at start-up."""

    base_url: str
    owner_id: int
    client_id: str
    client_secret: str
    signing_key: str
    storage_key: str
    redirect_uris: tuple[str, ...]


def _required(environ: Mapping[str, str], name: str) -> str:
    value = environ.get(name, "").strip()
    if not value:
        raise ServerError(f"{name} is missing")
    return value


# A signing key of 32 random bytes, as `openssl rand -hex 32` gives (64 characters), or in
# base64 (43 or more). The distinct characters catch a key typed by hand, such as "aaaa...".
SIGNING_KEY_LENGTH = 43
SIGNING_KEY_SYMBOLS = 8


def _signing_key(value: str) -> str:
    """The key that signs the MCP tokens: a guessable one would let anyone forge a token."""
    if len(value) < SIGNING_KEY_LENGTH or len(set(value)) < SIGNING_KEY_SYMBOLS:
        raise ServerError(
            "TRAMA_MCP_OAUTH_SIGNING_KEY must be at least 32 random bytes:"
            " generate it with `openssl rand -hex 32`"
        )
    return value


def _owner_id(value: str) -> int:
    if not value.isdecimal():
        raise ServerError("TRAMA_MCP_GITHUB_OWNER_ID must be the numeric id of a GitHub account")
    return int(value)


def loopback_callback(name: str, host: str, value: str) -> str:
    """Accept one exact local CLI callback on a fixed port."""
    match = re.fullmatch(rf"http://{re.escape(host)}:([1-9][0-9]{{0,4}})/callback", value)
    if match is None or int(match[1]) > MAX_PORT:
        raise ServerError(f"{name} must be http://{host}:<port>/callback")
    return value


def read_settings(environ: Mapping[str, str]) -> ServerSettings:
    """The TRAMA_MCP_* settings for ChatGPT, OpenCode and Claude Code, checked.

    Raises:
        ServerError: a variable is missing, empty or out of its form.
    """
    resource = urlsplit(_required(environ, "TRAMA_MCP_RESOURCE"))
    if (
        resource.scheme != "https"
        or resource.hostname is None
        or resource.netloc != resource.hostname
        or resource.path != "/mcp"
        or resource.query
        or resource.fragment
    ):
        raise ServerError("TRAMA_MCP_RESOURCE must be the external HTTPS URL of /mcp")

    callback = environ.get("TRAMA_MCP_CHATGPT_REDIRECT_URI", CHATGPT_REDIRECT)
    redirect = urlsplit(callback)
    if (
        redirect.scheme != "https"
        or redirect.netloc != "chatgpt.com"
        or not re.fullmatch(
            r"/(?:connector_platform_oauth_redirect|connector/oauth/[A-Za-z0-9_-]+)",
            redirect.path,
        )
        or redirect.query
        or redirect.fragment
        or "*" in callback
    ):
        raise ServerError("TRAMA_MCP_CHATGPT_REDIRECT_URI must be an exact ChatGPT OAuth callback")

    redirect_uris = [callback]
    for name, host in (
        ("TRAMA_MCP_OPENCODE_REDIRECT_URI", "127.0.0.1"),
        ("TRAMA_MCP_CLAUDE_CODE_REDIRECT_URI", "localhost"),
    ):
        local_callback = environ.get(name, "").strip()
        if local_callback:
            redirect_uris.append(loopback_callback(name, host, local_callback))

    return ServerSettings(
        base_url=f"https://{resource.netloc}",
        owner_id=_owner_id(_required(environ, "TRAMA_MCP_GITHUB_OWNER_ID")),
        client_id=_required(environ, "TRAMA_MCP_GITHUB_CLIENT_ID"),
        client_secret=_required(environ, "TRAMA_MCP_GITHUB_CLIENT_SECRET"),
        signing_key=_signing_key(_required(environ, "TRAMA_MCP_OAUTH_SIGNING_KEY")),
        storage_key=_required(environ, "TRAMA_MCP_OAUTH_STORAGE_KEY"),
        redirect_uris=tuple(redirect_uris),
    )


def create_oauth(
    settings: ServerSettings, volume: Path, transport: httpx.AsyncBaseTransport | None = None
) -> OAuthProxy:
    """The OAuth endpoints on the Fly app; transport reaches GitHub, for tests."""
    return GitHubOwnerOAuth(
        owner=GitHubOwner(settings.owner_id, transport),
        settings=settings,
        storage=FernetEncryptionWrapper(
            FileTreeStore(data_directory=volume / "oauth"),
            fernet=Fernet(settings.storage_key.encode()),
        ),
    )


def create_server(
    settings: ServerSettings,
    volume: Path = VOLUME,
    transport: httpx.AsyncBaseTransport | None = None,
) -> FastMCP:
    """Expose a single read-only tool over authenticated streamable HTTP."""
    active = volume / "active"
    server = FastMCP(
        "trama", auth=create_oauth(settings, volume, transport), mask_error_details=True
    )
    server.tool(name=TOOL, annotations=QUERY_ANNOTATIONS)(memory_search_tool(active))

    @server.custom_route("/healthz", methods=["GET"])
    async def health(_request: Request) -> PlainTextResponse:
        return PlainTextResponse("ok")

    @server.custom_route("/readyz", methods=["GET"])
    async def ready(_request: Request) -> PlainTextResponse:
        if await anyio.to_thread.run_sync(lambda: current_index(active.resolve())):
            return PlainTextResponse("ready")
        return PlainTextResponse("unavailable", status_code=503)

    return server


def serve(volume: Path = VOLUME) -> None:
    """Run the server on the Fly machine, over streamable HTTP on port 8080."""
    create_server(read_settings(os.environ), volume).run(
        transport="streamable-http",
        host="0.0.0.0",
        port=8080,
        path="/mcp",
        stateless_http=True,
        json_response=True,
        uvicorn_config={"access_log": False},
    )


if __name__ == "__main__":
    serve()
