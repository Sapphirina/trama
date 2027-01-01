"""The OpenAI-compatible model, with a fake post."""

import json
from dataclasses import replace
from typing import Any

import pytest

from trama.config import DreamSettings
from trama.dream.context import DreamError
from trama.dream.model import OpenAICompatible


def test_the_openai_compatible_request() -> None:
    sent: dict[str, Any] = {}

    def post(url: str, headers: dict[str, str], body: bytes, timeout: float) -> bytes:
        sent.update(url=url, headers=headers, body=json.loads(body))
        return json.dumps({"choices": [{"message": {"content": "{}"}}]}).encode()

    model = OpenAICompatible("https://api.example/v1", "x/y", "key", post=post)
    assert model.complete("system", "user") == "{}"
    assert sent["url"] == "https://api.example/v1/chat/completions"
    assert sent["headers"]["Authorization"] == "Bearer key"
    assert sent["body"]["model"] == "x/y"
    assert [m["role"] for m in sent["body"]["messages"]] == ["system", "user"]
    assert "reasoning_effort" not in sent["body"]


def test_the_request_carries_the_reasoning_effort() -> None:
    sent: dict[str, Any] = {}

    def post(url: str, headers: dict[str, str], body: bytes, timeout: float) -> bytes:
        sent.update(json.loads(body))
        return json.dumps({"choices": [{"message": {"content": "{}"}}]}).encode()

    settings = DreamSettings(model="m", api_key_env="TRAMA_TEST_KEY", reasoning_effort="medium")
    model = OpenAICompatible.from_settings(settings, {"TRAMA_TEST_KEY": "key"})
    replace(model, post=post).complete("s", "u")
    assert sent["reasoning_effort"] == "medium"


def test_an_empty_reply_from_the_model_is_an_error() -> None:
    model = OpenAICompatible("u", "m", "k", post=lambda *_: b'{"choices": []}')
    with pytest.raises(DreamError, match="choices"):
        model.complete("s", "u")


def test_the_model_needs_a_name_and_a_key() -> None:
    with pytest.raises(DreamError, match=r"dream\.model"):
        OpenAICompatible.from_settings(DreamSettings(), {})
    with pytest.raises(DreamError, match="TRAMA_TEST_KEY"):
        OpenAICompatible.from_settings(DreamSettings(model="m", api_key_env="TRAMA_TEST_KEY"), {})
