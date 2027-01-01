"""Read a repository through git objects only, never through the working tree.

A gate reads what a commit says, so the files of the change being checked cannot change
how they are read.
"""

import subprocess
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from trama.config import DESCRIPTIONS
from trama.journal.layout import JOURNAL

REGULAR = "100644"


class GitRefError(ValueError):
    """A revision given to the gate names no commit."""


@dataclass(frozen=True, slots=True)
class Change:
    """One path changed between two commits, with its git status and new file mode."""

    status: str
    path: str
    mode: str


class Repository(Protocol):
    """The git objects that the gates read: a change set, and files at a commit."""

    def changes(self, base: str, head: str) -> list[Change]:
        """Paths that head changed since its merge base with base."""
        ...

    def journal(self, commit: str) -> Mapping[str, str]:
        """The text of every Journal file at commit, by repository path, as read_journal."""
        ...

    def read(self, commit: str, path: str) -> str:
        """The text of one file at commit."""
        ...

    def merge_base(self, base: str, head: str) -> str:
        """The commit where head left base."""
        ...


@dataclass(frozen=True, slots=True)
class GitRepository:
    """A Repository backed by the git command in root."""

    root: Path

    def _git(self, *args: str, stdin: bytes | None = None) -> bytes:
        return subprocess.run(
            ["git", *args], cwd=self.root, input=stdin, capture_output=True, check=True
        ).stdout

    def commit(self, ref: str) -> str:
        """The full hash of the commit ref names.

        A ref that starts with "-" is read as a ref, never as an option, so a value given on
        the command line cannot change how git runs.

        Raises:
            GitRefError: ref names no commit.
        """
        try:
            found = self._git(
                "rev-parse", "--verify", "--quiet", "--end-of-options", f"{ref}^{{commit}}"
            )
        except subprocess.CalledProcessError:
            raise GitRefError(f"{ref!r} is not a commit") from None
        return found.decode().strip()

    def changes(self, base: str, head: str) -> list[Change]:
        """Paths that head changed since its merge base with base."""
        raw = self._git("diff", "--raw", "--no-renames", "-z", f"{base}...{head}")
        fields = raw.decode().split("\0")
        found = []
        for meta, path in zip(fields[0::2], fields[1::2], strict=False):
            if meta:
                _, mode, _, _, status = meta.lstrip(":").split(" ")
                found.append(Change(status, path, mode))
        return found

    def journal(self, commit: str) -> Mapping[str, str]:
        """The text of every Journal file at commit, by repository path, as read_journal."""
        listing = self._git("ls-tree", "-r", "-z", commit, "--", JOURNAL.as_posix()).decode()
        blobs = []
        for line in filter(None, listing.split("\0")):
            meta, path = line.split("\t", 1)
            mode, kind, sha = meta.split(" ")
            name = path.rsplit("/", 1)[-1]
            if (
                kind == "blob"
                and mode == REGULAR
                and path.endswith(".md")
                and name not in DESCRIPTIONS
            ):
                blobs.append((path, sha))
        batch = self._git("cat-file", "--batch", stdin="".join(f"{s}\n" for _, s in blobs).encode())
        texts: dict[str, str] = {}
        offset = 0
        for path, _ in blobs:
            end = batch.index(b"\n", offset)
            size = int(batch[offset:end].split(b" ")[2])
            texts[path] = batch[end + 1 : end + 1 + size].decode("utf-8")
            offset = end + 1 + size + 1
        return texts

    def read(self, commit: str, path: str) -> str:
        """The text of path at commit."""
        return self._git("show", f"{commit}:{path}").decode("utf-8")

    def merge_base(self, base: str, head: str) -> str:
        """The commit where head left base."""
        return self._git("merge-base", base, head).decode().strip()
