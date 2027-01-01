"""Paths, URLs, revisions and errors that could leak the memory or a key are refused."""

import threading
import urllib.error
from collections.abc import Iterator
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
from click.testing import CliRunner

from trama.cli import main
from trama.config import ConfigError, load, parse
from trama.dream.context import DreamError, prepare
from trama.dream.model import _post
from trama.journal.add import NewEntry, add, read_journal
from trama.knowledge import read_notes
from trama.memory.index import DATABASE, current_index, rebuild
from trama.memory.status import status
from trama.paths import PathError, inside
from trama_toml import configure

USAGE_ERROR = 2
DREAMED = date(2026, 12, 28)


def config(dream: str) -> str:
    return f'format = 1\n\n[journal]\ntimezone = "UTC"\n\n[dream]\n{dream}\n'


@pytest.mark.parametrize("prompt", ["/etc/passwd", "../outside.md", "routines/../../x.md", ""])
def test_a_prompt_outside_the_repository_is_refused(prompt: str) -> None:
    with pytest.raises(ConfigError, match=r"dream\.prompt must be a relative path"):
        parse(config(f"prompt = {prompt!r}"))


def test_a_prompt_through_a_symbolic_link_is_refused(dream_root: Path, tmp_path: Path) -> None:
    secret = tmp_path.parent / "secret.md"
    secret.write_text("not for the model\n")
    (dream_root / "prompt.md").symlink_to(secret)
    (dream_root / "trama.toml").write_text(config('prompt = "prompt.md"'))
    with pytest.raises(PathError, match="symbolic link"):
        prepare(dream_root, load(dream_root), DREAMED)


@pytest.mark.parametrize(
    "url",
    ["http://api.example/v1", "ftp://api.example", "https://user:pw@api.example/v1", "api.example"],
)
def test_a_base_url_that_would_expose_the_key_is_refused(url: str) -> None:
    with pytest.raises(ConfigError, match=r"dream\.base_url must"):
        parse(config(f"base_url = {url!r}"))


@pytest.mark.parametrize(
    "url",
    ["https://openrouter.ai/api/v1", "http://localhost:8080/v1", "http://127.0.0.1:11434/v1"],
)
def test_https_or_loopback_is_accepted(url: str) -> None:
    assert parse(config(f"base_url = {url!r}")).dream.base_url == url


class _Provider(BaseHTTPRequestHandler):
    """Redirects /moved to /leak, and refuses /refused with a body that echoes the request."""

    hits: list[str]

    def do_POST(self) -> None:
        self.hits.append(self.path)
        if self.path == "/moved":
            self.send_response(302)
            self.send_header("Location", "/leak")
            self.end_headers()
        else:
            body = b"echo: Authorization: Bearer the-key"
            self.send_response(500)
            self.send_header("x-request-id", "req-42")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        """Keep the test output quiet."""


@pytest.fixture
def provider() -> Iterator[tuple[str, list[str]]]:
    hits: list[str] = []
    handler = type("Handler", (_Provider,), {"hits": hits})
    server = HTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}", hits
    server.shutdown()
    server.server_close()


def test_a_redirect_is_not_followed(provider: tuple[str, list[str]]) -> None:
    base, hits = provider
    with pytest.raises(DreamError, match="302"):
        _post(f"{base}/moved", {"Authorization": "Bearer the-key"}, b"{}", 5)
    assert hits == ["/moved"]


def test_the_provider_error_keeps_only_the_status_and_the_request_id(
    provider: tuple[str, list[str]],
) -> None:
    base, _ = provider
    with pytest.raises(DreamError) as refused:
        _post(f"{base}/refused", {}, b"{}", 5)
    assert str(refused.value) == "the model answered 500 (request id req-42)"
    assert isinstance(refused.value.__cause__, urllib.error.HTTPError)


@pytest.mark.parametrize("ref", ["--output=/tmp/trama-leak", "-p", "no-such-branch"])
def test_the_gate_reads_revisions_only_as_commits(dream_root: Path, ref: str) -> None:
    result = CliRunner().invoke(
        main, ["--root", str(dream_root), "validate", "--expect", "entry", "--", ref, "main"]
    )
    assert result.exit_code == 1
    assert "is not a commit" in result.stderr
    assert not Path("/tmp/trama-leak").exists()


def test_the_command_line_cannot_set_the_clock(dream_root: Path) -> None:
    for args in (["validate", "--expect", "entry", "main", "main"], ["journal", "list"]):
        result = CliRunner().invoke(
            main, ["--root", str(dream_root), "--now", "2020-01-01T00:00", *args]
        )
        assert result.exit_code == USAGE_ERROR
        assert "No such option '--now'" in result.stderr


@pytest.mark.parametrize("relative", ["/etc/passwd", "../x", "a/../../x", ""])
def test_inside_refuses_a_path_that_leaves_the_root(tmp_path: Path, relative: str) -> None:
    with pytest.raises(PathError, match="relative path inside"):
        inside(tmp_path, relative)


def test_a_symlinked_context_file_is_not_read(dream_root: Path, tmp_path: Path) -> None:
    outside = tmp_path.parent / "elsewhere.md"
    outside.write_text("Someone else's memory.\n")
    (dream_root / "MEMORY.md").unlink()
    (dream_root / "MEMORY.md").symlink_to(outside)
    with pytest.raises(PathError, match="symbolic link"):
        prepare(dream_root, load(dream_root), DREAMED)
    with pytest.raises(PathError, match="symbolic link"):
        status(dream_root, load(dream_root).context)


def test_a_symlinked_knowledge_folder_is_not_read(dream_root: Path, tmp_path: Path) -> None:
    outside = tmp_path.parent / "notes"
    outside.mkdir()
    (outside / "secret.md").write_text("# Secret\n")
    knowledge = dream_root / "memory/knowledge"
    for path in knowledge.iterdir():
        path.unlink()
    knowledge.rmdir()
    knowledge.symlink_to(outside, target_is_directory=True)
    with pytest.raises(PathError, match="symbolic link"):
        read_notes(dream_root)


def test_a_new_entry_is_not_written_through_a_symlink(root: Path, tmp_path: Path) -> None:
    outside = tmp_path.parent / "outside-journal"
    outside.mkdir()
    (root / "memory/journal/2026").symlink_to(outside, target_is_directory=True)
    moment = datetime(2026, 12, 29, 9, 20, tzinfo=load(root).timezone)
    with pytest.raises(PathError, match="symbolic link"):
        add(root, NewEntry("Lamp", "Text.", moment, "session/test"), moment, load(root).policy)
    assert not any(outside.iterdir())
    assert read_journal(root) == {}


def test_a_symlinked_journal_is_not_read(tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    (outside / "2026").mkdir(parents=True)
    root = tmp_path / "repo"
    (root / "memory").mkdir(parents=True)
    (root / "memory/journal").symlink_to(outside, target_is_directory=True)
    with pytest.raises(PathError, match="symbolic link"):
        read_journal(root)


def test_the_index_is_not_written_through_a_symlink(memory_root: Path, tmp_path: Path) -> None:
    outside = tmp_path.parent / "outside-local"
    outside.mkdir()
    (memory_root / DATABASE.parent).symlink_to(outside, target_is_directory=True)
    with pytest.raises(PathError, match="symbolic link"):
        rebuild(memory_root)
    configure(memory_root)
    refused = CliRunner().invoke(main, ["--root", str(memory_root), "index", "build"])
    assert refused.exit_code == 1
    assert "symbolic link" in refused.stderr
    assert not any(outside.iterdir())


def test_an_index_behind_a_symlink_is_ignored(memory_root: Path, tmp_path: Path) -> None:
    rebuild(memory_root)
    outside = tmp_path.parent / "moved-local"
    (memory_root / DATABASE.parent).rename(outside)
    (memory_root / DATABASE.parent).symlink_to(outside, target_is_directory=True)
    assert current_index(memory_root) is None


def test_a_symlinked_trama_toml_is_not_read(root: Path, tmp_path: Path) -> None:
    outside = tmp_path.parent / "elsewhere.toml"
    outside.write_text((root / "trama.toml").read_text())
    (root / "trama.toml").unlink()
    (root / "trama.toml").symlink_to(outside)
    with pytest.raises(PathError, match="symbolic link"):
        load(root)
