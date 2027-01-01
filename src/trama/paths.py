"""Paths under a memory repository's root that never leave it.

The Journal, the KnowledgeDB, the context files, the dream prompt and the dream report go
through inside(), so a trama.toml value, a note id or a symbolic link cannot point them
outside the root. Two paths do not go through it yet: trama.toml itself (config.load) and
the index under .local/ (memory.index).
"""

from pathlib import Path, PurePath, PurePosixPath


class PathError(ValueError):
    """A path leaves the repository: absolute, with "..", or through a symbolic link."""


def inside(root: Path, relative: str | PurePath) -> Path:
    """The path relative names under root, checked to stay under root.

    Raises:
        PathError: relative is empty or absolute, has a ".." part, or crosses a symbolic
            link, including at its last part.
    """
    pure = PurePosixPath(PurePath(relative).as_posix())
    if not pure.parts or pure.is_absolute() or Path(relative).is_absolute() or ".." in pure.parts:
        raise PathError(f"{relative} must be a relative path inside the repository")
    current = root
    for part in pure.parts:
        current = current / part
        if current.is_symlink():
            raise PathError(f"{relative} goes through a symbolic link: {pure}")
    return current
