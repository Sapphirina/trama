"""The model a dream round asks, behind a small protocol so that tests need no network.

OpenAICompatible speaks the chat completions API that OpenRouter and most providers
offer. The engine does not trust the provider's JSON mode: it extracts and checks the
answer itself, and asks again once with the problems when it is refused.
"""

import json
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from email.message import Message
from typing import IO, Any, NoReturn, Protocol, override

from trama.config import DreamSettings
from trama.dream.context import DreamError

type Post = Callable[[str, dict[str, str], bytes, float], bytes]


class Model(Protocol):
    """A chat model that the dream asks for its answer."""

    def complete(self, system: str, user: str) -> str:
        """The model's reply to one system and one user message."""
        ...


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Refuse every redirect: following one would send the key to the host it names."""

    @override
    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: IO[bytes],
        code: int,
        msg: str,
        headers: Message,
        newurl: str,
    ) -> NoReturn:
        """Raise instead of building the request to newurl."""
        raise urllib.error.HTTPError(
            req.full_url, code, f"redirect to {newurl} refused", headers, fp
        )


_OPENER = urllib.request.build_opener(_NoRedirect())


def failure(error: urllib.error.HTTPError) -> DreamError:
    """The provider's refusal, by status and request id only.

    The body is left out: providers may echo the request there, and the message reaches the
    workflow's logs.
    """
    request_id = error.headers.get("x-request-id") if error.headers else None
    suffix = f" (request id {request_id})" if request_id else ""
    return DreamError(f"the model answered {error.code}{suffix}")


def _post(url: str, headers: dict[str, str], body: bytes, timeout: float) -> bytes:
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with _OPENER.open(request, timeout=timeout) as response:
            return response.read()
    except urllib.error.HTTPError as error:
        raise failure(error) from error
    except (urllib.error.URLError, TimeoutError) as error:
        raise DreamError(f"could not reach the model: {error}") from error


@dataclass(frozen=True, slots=True)
class OpenAICompatible:
    """A chat completions endpoint: base_url + /chat/completions."""

    base_url: str
    model: str
    api_key: str
    post: Post = _post
    timeout: float = 600.0
    reasoning_effort: str | None = None

    @classmethod
    def from_settings(cls, settings: DreamSettings, environ: Mapping[str, str]) -> OpenAICompatible:
        """The model of [dream], with its key read from environ under dream.api_key_env."""
        if not settings.model:
            raise DreamError("dream.model is missing from trama.toml")
        key = environ.get(settings.api_key_env)
        if not key:
            raise DreamError(f"the variable {settings.api_key_env} with the model's key is missing")
        return cls(
            settings.base_url.rstrip("/"),
            settings.model,
            key,
            reasoning_effort=settings.reasoning_effort,
        )

    def complete(self, system: str, user: str) -> str:
        """The text of the first choice of one chat completion.

        Raises:
            DreamError: the reply has no text in choices[0].message.content.
        """
        body: dict[str, Any] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "response_format": {"type": "json_object"},
        }
        if self.reasoning_effort:
            body["reasoning_effort"] = self.reasoning_effort
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        raw = self.post(
            f"{self.base_url}/chat/completions",
            headers,
            json.dumps(body, ensure_ascii=False).encode("utf-8"),
            self.timeout,
        )
        try:
            content = json.loads(raw)["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as error:
            raise DreamError("the model's reply has no choices[0].message.content") from error
        if not isinstance(content, str):
            raise DreamError("the model's reply was empty")
        return content
