"""Rebuild the index from an archive of the memory and make it the active snapshot atomically."""

import fcntl
import grp
import hashlib
import json
import os
import re
import shutil
import tarfile
from dataclasses import dataclass
from datetime import date
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from typing import TypedDict

from trama.memory.index import DATABASE, current_index, rebuild
from trama.memory.records import COLLECTIONS
from trama.server.errors import ServerError

COMMIT = re.compile(r"[a-f0-9]{40}")
SHA256 = re.compile(r"[a-f0-9]{64}")
MAX_BYTES = 64 * 1024 * 1024
MAX_PATHS = 10_000


@dataclass(frozen=True, slots=True)
class Package:
    """An archive of the memory at one commit, as the workflow sends it, and its checksum."""

    archive: Path
    commit: str
    day: date
    revision: str
    digest: str


class Publication(TypedDict):
    """The receipt saved as publication.json next to each published snapshot."""

    commit: str
    day: str
    index_revision: str


def _allowed_member(member: tarfile.TarInfo, path: PurePosixPath) -> bool:
    """Accept L2/L3 Markdown files and the directories that lead to or hold them."""
    if member.isdir():
        return any(c.is_relative_to(path) or path.is_relative_to(c) for c in COLLECTIONS)
    return (
        member.isfile()
        and path.suffix == ".md"
        and any(path.is_relative_to(c) for c in COLLECTIONS)
    )


def unpack(
    archive_path: Path, destination: Path, digest: str, *, max_bytes: int = MAX_BYTES
) -> None:
    """Check the archive checksum and extract only safe L2/L3 entries within the limits."""
    with archive_path.open("rb") as bundle:
        if os.fstat(bundle.fileno()).st_size > max_bytes:
            raise ServerError("the package exceeds the maximum size")
        if hashlib.file_digest(bundle, "sha256").hexdigest() != digest:
            raise ServerError("the package's SHA-256 does not match")
        bundle.seek(0)
        with tarfile.open(fileobj=bundle, mode="r:gz") as archive:
            names: set[PurePosixPath] = set()
            size = 0
            for member in archive:
                path = PurePosixPath(member.name)
                if path.is_absolute() or ".." in path.parts or path in names:
                    raise ServerError("unsafe path in the package")
                names.add(path)
                if not _allowed_member(member, path):
                    raise ServerError("the package has content outside L2/L3 or a special file")
                size += member.size
                if size > max_bytes or len(names) > MAX_PATHS:
                    raise ServerError("the extracted package exceeds the limit")
                archive.extract(member, destination, filter="data")


def make_readable(path: Path, group: int | None) -> None:
    """Let group read path, and no one else but its owner; without a group, set only the mode."""
    if group is not None:
        os.chown(path, -1, group)
    path.chmod(0o750 if path.is_dir() else 0o640)


def _prune(snapshots: Path, keep: tuple[Path, ...]) -> None:
    """Remove the published snapshots other than keep.

    The one that was active until now stays, because a query may still be reading it.
    """
    for path in snapshots.iterdir():
        if not path.name.startswith(".") and path.is_dir() and path.resolve() not in keep:
            shutil.rmtree(path)


def _already_published(
    active: Path, *, day: date, commit: str, revision: str
) -> Publication | None:
    """Return the active receipt if this run is already live; reject an older or rival run."""
    if not active.is_symlink():
        return None
    previous: Publication = json.loads((active / "publication.json").read_text())
    previous_day = date.fromisoformat(previous["day"])
    if day < previous_day or (day == previous_day and commit != previous["commit"]):
        raise ServerError(
            "the published snapshot is not replaced by an earlier day or by another commit"
        )
    if day == previous_day and current_index(active.resolve()) == revision:
        return previous
    return None


def publish(volume: Path, package: Package, *, group: int | None = None) -> Publication:
    """Rebuild the index from a memory archive and make it the active snapshot atomically.

    Returns:
        The publication receipt. Republishing the active run returns its receipt.

    Raises:
        ServerError: the package or its identifiers are refused, or it would replace the
            active snapshot with an older day or another commit of the same day.
        RecallError: the archive's sources do not match the revision of the package.
    """
    archive, commit, day = package.archive, package.commit, package.day
    revision, digest = package.revision, package.digest
    if not COMMIT.fullmatch(commit) or not all(SHA256.fullmatch(v) for v in (revision, digest)):
        raise ServerError("invalid commit or checksum")
    volume = volume.resolve(strict=True)
    snapshots = volume / "snapshots"
    snapshots.mkdir(mode=0o750, exist_ok=True)
    make_readable(snapshots, group)
    active = volume / "active"
    with (volume / ".publish.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        previous = _already_published(active, day=day, commit=commit, revision=revision)
        if previous is not None:
            return previous
        with TemporaryDirectory(prefix=".incoming-", dir=snapshots) as temporary:
            staging = Path(temporary) / "snapshot"
            staging.mkdir()
            unpack(archive, staging, digest)
            for parent, _, files in staging.walk():
                make_readable(parent, group)
                for name in files:
                    make_readable(parent / name, group)
            result = rebuild(staging, expected_revision=revision)
            if not all(result["records"].values()) or current_index(staging) != revision:
                raise ServerError("the published index must have checked records of L2 and L3")
            make_readable((staging / DATABASE).parent, group)
            make_readable(staging / DATABASE, group)
            receipt: Publication = {
                "commit": commit,
                "day": day.isoformat(),
                "index_revision": revision,
            }
            metadata = staging / "publication.json"
            metadata.write_text(json.dumps(receipt) + "\n", encoding="utf-8")
            make_readable(metadata, group)
            # Renaming the staging directory preserves the source files' metadata.
            final = (
                snapshots
                / f"{day.isoformat()}-{commit}-{Path(temporary).name.removeprefix('.incoming-')}"
            )
            staging.rename(final)
            candidate = Path(temporary) / "active"
            candidate.symlink_to(final.relative_to(volume), target_is_directory=True)
            replaced = active.resolve() if active.is_symlink() else None
            os.replace(candidate, active)
        _prune(snapshots, tuple(path for path in (final.resolve(), replaced) if path))
        return receipt


UPLOAD = re.compile(r"trama-snapshot-[0-9]+-[0-9]+\.tar\.gz")
GROUP = "trama"


def publish_upload(package: Package) -> Publication:
    """Publish an archive the workflow uploaded to /tmp on the machine, and remove it."""
    archive = package.archive
    if archive.parent != Path("/tmp") or not UPLOAD.fullmatch(archive.name):
        raise ServerError("expected a temporary package uploaded by the workflow")
    try:
        return publish(Path("/data"), package, group=grp.getgrnam(GROUP).gr_gid)
    finally:
        archive.unlink(missing_ok=True)
