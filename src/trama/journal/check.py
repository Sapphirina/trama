"""Check that a change only adds one new, well-formed Journal entry.

This is the gate of the automatic Journal PRs. It reads git objects only, never the
working tree, so the files in the checked branch cannot change how they are read.
"""

from datetime import datetime

from trama.config import Policy
from trama.git import REGULAR, Repository
from trama.journal.entries import Entry, EntryError, check_new, entries


def check(repository: Repository, base: str, head: str, now: datetime, policy: Policy) -> Entry:
    """The one entry that head adds, checked against the Journal at base.

    base is the branch the entry goes into, as it is now; head is the proposed commit.
    Only the change since their merge base counts, so an entry based on an older main is
    still accepted, and its id and key are compared with everything main has today. The
    entry must be dated within the policy's window, as of now. Nothing is reserved: whoever
    merges runs the check again against main at merge time, one merge at a time, or two PRs
    with the same key could both pass.
    """
    changes = repository.changes(base, head)
    if len(changes) != 1:
        raise EntryError(f"a Journal PR adds a single file, and this one changes {len(changes)}")
    (change,) = changes
    if change.status != "A":
        raise EntryError(f"a Journal PR only adds, and this one modifies {change.path}")
    if change.mode != REGULAR:
        raise EntryError(f"the entry must be a regular file: {change.path}")
    journal = repository.journal(base)
    if change.path in journal:
        # The status comes from the merge base, so main may have gained this path since.
        raise EntryError(f"the file already exists at base: {change.path}")
    return check_new(change.path, repository.read(head, change.path), entries(journal), now, policy)
