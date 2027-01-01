"""Characterize the checks that publish runs before it touches the active snapshot."""

import hashlib
import io
import stat
import tarfile
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import pytest
from fastmcp.exceptions import ToolError

from memory_tree import write_memory_tree
from trama.journal.layout import JOURNAL
from trama.knowledge import KNOWLEDGE
from trama.memory.index import current_index, source_stamp
from trama.memory.records import RecallError
from trama.server import snapshot
from trama.server.errors import ServerError
from trama.server.query_tool import QueryResult, memory_search_tool
from trama.server.snapshot import Package, Publication, publish

COMMIT = "a" * 40
DAY = date(2026, 12, 5)


@pytest.fixture
def sources(tmp_path: Path) -> Path:
    return write_memory_tree(tmp_path / "sources")


@pytest.fixture
def volume(tmp_path: Path) -> Path:
    path = tmp_path / "volume"
    path.mkdir()
    return path


def bundle(sources: Path, path: Path, *extra: tuple[tarfile.TarInfo, bytes]) -> str:
    with tarfile.open(path, "w:gz") as archive:
        for collection in (KNOWLEDGE, JOURNAL):
            archive.add(sources / collection, arcname=collection.as_posix())
        for information, data in extra:
            archive.addfile(information, io.BytesIO(data))
    return hashlib.sha256(path.read_bytes()).hexdigest()


def regular(name: str, data: bytes = b"x\n") -> tuple[tarfile.TarInfo, bytes]:
    information = tarfile.TarInfo(name)
    information.size = len(data)
    return information, data


def test_publish_writes_receipt_and_activates_snapshot(
    sources: Path, volume: Path, tmp_path: Path
) -> None:
    archive = tmp_path / "memory.tar.gz"
    digest = bundle(sources, archive)
    revision = source_stamp(sources, content=True)
    receipt = publish(volume, Package(archive, COMMIT, DAY, revision, digest))
    assert receipt == {"commit": COMMIT, "day": "2026-12-05", "index_revision": revision}
    active = volume / "active"
    assert active.is_symlink()
    assert (active / "publication.json").read_text() == (
        f'{{"commit": "{COMMIT}", "day": "2026-12-05", "index_revision": "{revision}"}}\n'
    )
    assert (
        active / "publication.json"
    ).stat().st_mode & 0o777 == stat.S_IRUSR | stat.S_IWUSR | stat.S_IRGRP


def test_publish_keeps_only_the_active_snapshot_and_the_one_before(
    sources: Path, volume: Path, tmp_path: Path
) -> None:
    archive = tmp_path / "memory.tar.gz"
    revision = source_stamp(sources, content=True)
    actives = []
    for offset in range(3):
        digest = bundle(sources, archive)
        day = date(2026, 12, 5 + offset)
        publish(volume, Package(archive, COMMIT, day, revision, digest))
        actives.append((volume / "active").resolve())
    kept = sorted(path for path in (volume / "snapshots").iterdir())
    assert kept == sorted(actives[1:])
    assert (volume / "active").resolve() == actives[2]


@pytest.mark.parametrize(
    ("commit", "revision", "digest"),
    [("abc", "0" * 64, "0" * 64), (COMMIT, "xyz", "0" * 64), (COMMIT, "0" * 64, "XYZ")],
)
def test_publish_rejects_malformed_identifiers(
    volume: Path, tmp_path: Path, commit: str, revision: str, digest: str
) -> None:
    with pytest.raises(ServerError, match="invalid commit or checksum"):
        publish(volume, Package(tmp_path / "x.tar.gz", commit, DAY, revision, digest))
    assert list(volume.iterdir()) == []


@pytest.mark.parametrize(
    ("extra", "error"),
    [
        ([regular("/etc/passwd.md")], "unsafe path in the package"),
        ([regular("memory/knowledge/../x.md")], "unsafe path in the package"),
        ([regular("memory/knowledge/bench.md")], "unsafe path in the package"),
        ([regular("memory/MEMORY.md")], "content outside L2/L3"),
        ([regular("MEMORY.md")], "content outside L2/L3"),
        ([regular("USER.md")], "content outside L2/L3"),
        ([regular("memory/knowledge/note.txt")], "content outside L2/L3"),
    ],
)
def test_unpack_rejects_unsafe_members(
    sources: Path,
    tmp_path: Path,
    extra: list[tuple[tarfile.TarInfo, bytes]],
    error: str,
) -> None:
    archive = tmp_path / "memory.tar.gz"
    digest = bundle(sources, archive, *extra)
    destination = tmp_path / "out"
    destination.mkdir()
    with pytest.raises(ServerError, match=error):
        snapshot.unpack(archive, destination, digest)


def test_unpack_rejects_a_checksum_mismatch(sources: Path, tmp_path: Path) -> None:
    archive = tmp_path / "memory.tar.gz"
    bundle(sources, archive)
    with pytest.raises(ServerError, match="SHA-256 does not match"):
        snapshot.unpack(archive, tmp_path, "0" * 64)


def test_unpack_rejects_an_oversized_archive(sources: Path, tmp_path: Path) -> None:
    archive = tmp_path / "memory.tar.gz"
    digest = bundle(sources, archive)
    with pytest.raises(ServerError, match="the package exceeds the maximum size"):
        snapshot.unpack(archive, tmp_path, digest, max_bytes=10)


def test_unpack_rejects_contents_past_the_extraction_limit(sources: Path, tmp_path: Path) -> None:
    archive = tmp_path / "memory.tar.gz"
    digest = bundle(sources, archive, regular("memory/knowledge/large.md", b"x" * 4096))
    destination = tmp_path / "out"
    destination.mkdir()
    with pytest.raises(ServerError, match="the extracted package exceeds the limit"):
        snapshot.unpack(archive, destination, digest, max_bytes=2048)


@dataclass(frozen=True, slots=True)
class Published:
    """The sources of a memory, the volume they are published to and the tool that reads it."""

    root: Path
    sources: Path
    volume: Path
    journal: Path
    tool: Callable[..., QueryResult]


@pytest.fixture
def published(tmp_path: Path) -> Published:
    root = tmp_path.resolve()
    sources = root / "sources"
    volume = root / "volume"
    volume.mkdir()
    note = sources / KNOWLEDGE / "bench.md"
    note.parent.mkdir(parents=True)
    note.write_text("Lilac lighthouse on the bench.\n", encoding="utf-8")
    journal = sources / JOURNAL / "2026/12/2026-12-05.md"
    journal.parent.mkdir(parents=True)
    journal.write_text("## Opening\n\nBlue lighthouse in the Journal.\n", encoding="utf-8")
    return Published(root, sources, volume, journal, memory_search_tool(volume / "active"))


def query(published: Published) -> QueryResult:
    return published.tool("Lighthouse", level="L3", require_index=True)


def publish_sources(
    published: Published, day: int, commit: str, *, rejected: bool = False, special: bool = False
) -> Publication:
    bundle = published.root / "memory.tar.gz"
    with tarfile.open(bundle, "w:gz") as archive:
        for collection in (KNOWLEDGE, JOURNAL):
            archive.add(published.sources / collection, arcname=collection.as_posix())
        if special:
            information = tarfile.TarInfo((JOURNAL / "unsafe.md").as_posix())
            information.type = tarfile.SYMTYPE
            information.linkname = "/etc/hosts"
            archive.addfile(information)
    revision = "0" * 64 if rejected else source_stamp(published.sources, content=True)
    digest = hashlib.sha256(bundle.read_bytes()).hexdigest()
    return publish(published.volume, Package(bundle, commit, date(2026, 12, day), revision, digest))


def test_only_publication_advances_the_journal_and_failures_keep_previous_snapshot(
    published: Published,
) -> None:
    with pytest.raises(ToolError):
        query(published)
    first = publish_sources(published, 5, "a" * 40)
    published.journal.write_text(published.journal.read_text() + "\nNew note: red lighthouse.\n")
    before = published.journal.read_bytes()
    result = query(published)
    assert result.index_revision == first["index_revision"]
    assert "red lighthouse" not in result.hits[0].text
    with pytest.raises(RecallError, match="differ from the expected revision"):
        publish_sources(published, 6, "b" * 40, rejected=True)
    with pytest.raises(ServerError):
        publish_sources(published, 6, "b" * 40, special=True)
    assert current_index((published.volume / "active").resolve()) == first["index_revision"]
    second = publish_sources(published, 6, "b" * 40)
    assert second["index_revision"] != first["index_revision"]
    assert publish_sources(published, 6, "b" * 40) == second
    with pytest.raises(ServerError):
        publish_sources(published, 5, "a" * 40)
    with pytest.raises(ServerError):
        publish_sources(published, 6, "c" * 40)
    hit = query(published).hits[0]
    assert "red lighthouse" in hit.text
    assert hit.path == published.journal.relative_to(published.sources).as_posix()
    assert published.journal.read_bytes() == before
    assert (published.volume / "active" / JOURNAL / "2026/12/2026-12-05.md").read_bytes() == before
