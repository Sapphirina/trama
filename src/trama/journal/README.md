# Journal

The Journal is an agent's log: the append-only account of what it lived. It lives in `memory/journal/` and is the source of the memory: the dream reads the new entries and consolidates what lasts into the KnowledgeDB and the bounded context files, citing where it came from. Nothing in the Journal is edited or deleted. A correction is a new entry, from today, in today's folder, with `fixes` pointing to the entry it corrects. No one writes in the folder of a day that has passed. The full format, which this README summarizes, is in [`SPEC.md`](../../../SPEC.md).

This package, `trama.journal`, holds the Journal format and the commands to write, check and read entries. Writers and readers use the same code: `layout.py` knows where the files are and how they split into entries, `entries.py` knows what an entry looks like and what its id is, and `compaction.py` closes a day, gathering the entries the dream read into the day file.

## The path of an entry

1. **Write.** The entry is a new file, `memory/journal/YYYY/MM/DD/HHMM-subject.md`. In a local session, `trama journal add` writes the file already in the right format. A writer without `trama` at hand, such as a routine that only has GitHub access, writes the same file following the format below.
2. **Open the PR.** One PR per entry, with one commit and one file, on a branch of its own.
3. **Pass the check.** `trama validate --expect entry` checks that the PR only adds that entry and that the entry is well formed and repeats nothing.
4. **Reach `main`.** Once it passes the check, the PR is merged without human review.
5. **Be dreamed.** The following night, the dream reads the day's loose entries, learns from them and gathers them into the day file, in the same commit.
6. **Be cited.** The KnowledgeDB and the dream report cite the entry by its id: `journal:<id>`.

## One entry per file

If each day were a single file, every write would append text to its end. Two writers on the same day, at the same time, would touch the end of the same file, and the second PR would conflict. That is how the previous format worked.

With one file per entry, two writes never touch the same file, so there is no conflict. That is why the check does not require the PR to start from the tip of `main`: an entry written on top of an older `main` is still valid, and the id and key comparison is made against the current `main`.

## The format of an entry

```markdown
## The workbench lamp · 09:20
<!-- journal id=2026-12-05-0920-the-workbench-lamp at=2026-12-05T09:20+00:00 by=session/claude-code -->

I moved the lamp to the left side of the workbench.
```

- **The title** is `## Title · HH:MM`, with the local time in the `journal.timezone` time zone of `trama.toml`.
- **The header** is an HTML comment right below the title. It does not show when the Markdown is rendered, and compaction copies it byte for byte. Its fields are:
  - `id`: the entry's id, `YYYY-MM-DD-HHMM-subject`, matching the day and the file name.
  - `at`: the date and time, with the time zone offset.
  - `by`: who wrote it, such as `session/claude-code` or `routine/nightly-check`.
  - `key` (optional): the key of an occurrence, such as `nightly-check@2026-12-05T23:00`. A routine that retries produces the same key, and the check refuses the second write. This way the package does not need to know each routine.
  - `fixes` (optional): the id of the entry this one corrects.
- **Then** come a blank line and the text, with a single entry per file.

## The id

Each entry has an id that does not change when it moves to another file.

- **With a header**, the id is the header's.
- **Without a header**, which is the case for entries written before the header existed, the id comes from the day and the title: `2026-09-14-first-entry`, or `2026-12-28-2300-nightly-check` when the title has a time. If two entries without a header would get the same id, the later ones, in path and line order, get `~2`, `~3`. A title with no letters or digits becomes `entry`.

This way, a Journal in an earlier format is read without changing a single byte.

## Closing a day

A loose file is an entry the dream has not read yet; the day file, `YYYY/MM/YYYY-MM-DD.md`, keeps the ones it has read. Closing is mechanical and append-only: the entries the dream read go, in name order, to the end of the day file, byte for byte. This way the dream's state is the layout itself, and no small files pile up beyond today's and yesterday's.

The dream closes only the files it read. An entry that arrives while it runs, or later (an 11 p.m. routine whose PR only lands at 02:30), stays loose and goes into the next run. That is why a day can have a day file and loose files at the same time.

Since the header travels with the entry, the id stays the same after closing, and a `journal:<id>` citation never needs rewriting. The `test_ids_survive_the_compaction` test checks this.

## The check

`trama validate --expect entry BASE HEAD` decides whether a Journal PR may go in. `BASE` is the current `main`, and `HEAD` is the proposed commit. It reads git objects only, never the working tree, and refuses the PR if:

- it changes anything other than **one** file since the merge base with `main`;
- the file is not **new** (changing, deleting or renaming is refused) or is not a regular file;
- the file is outside a `YYYY/MM/DD/` day folder, or is not exactly a title with a time, the header, a blank line and the text;
- the `id`, the file name, the title and `at` do not agree with each other, or `at` is outside the time zone of `trama.toml`;
- the `id` or the `key` already exist in the Journal on `main`, in any layout;
- `fixes` points to an id that does not exist;
- `at` is in the future or more than `journal.accept_days` days before today (with 1, today or yesterday). Yesterday is for the routine that starts before midnight and ends after it; a correction of an older day is an entry from today with `fixes`.

It does not read the branch name and knows nothing about the writers' routines. On a Journal with a few hundred entries, it runs in less than a tenth of a second.

The check holds for the `main` it ran against: it reserves neither the id nor the key. If two PRs with the same `key` and different paths, such as a routine that timed out and retried, run the check against the same `main`, both pass and go in without conflict. That is why whoever merges runs the check again against the `main` at merge time, one merge at a time, and merges only the PR that passes. How to serialize (a merge job with `concurrency` or a merge queue) is left to the PR that wires the check to automatic merging.

## Commands

```console
$ echo "I moved the lamp." | trama journal add "The workbench lamp" --by session/claude-code
{"id": "2026-12-29-0920-the-workbench-lamp", "path": "memory/journal/2026/12/29/0920-the-workbench-lamp.md"}

$ trama validate --expect entry origin/main HEAD
{"kind": "entry", "id": "2026-12-29-0920-the-workbench-lamp", "path": "memory/journal/2026/12/29/0920-the-workbench-lamp.md"}

$ trama journal list --day 2026-12-29
[{"id": "2026-12-29-0920-the-workbench-lamp", "day": "2026-12-29", "time": "09:20", "title": "The workbench lamp", "path": "memory/journal/2026/12/29/0920-the-workbench-lamp.md", "by": "session/claude-code", "key": null, "fixes": null}]

$ trama journal show 2026-12-29-0920-the-workbench-lamp
==> 2026-12-29-0920-the-workbench-lamp · memory/journal/2026/12/29/0920-the-workbench-lamp.md <==
## The workbench lamp · 09:20
<!-- journal id=2026-12-29-0920-the-workbench-lamp at=2026-12-29T09:20+00:00 by=session/claude-code -->

I moved the lamp.
```

- **`trama journal add TITLE`** reads the entry's text from standard input, or from a file with `--text`. The title goes without the time. The options are optional: `--at` (the default is now, and a time without an offset is in the time zone of `trama.toml`), `--by`, `--key` and `--fixes`. The command refuses and writes nothing if the entry is invalid, repeats an id or a key, or is outside the window of `trama.toml`.
- **`trama validate --expect entry BASE HEAD`** prints the kind, the id and the path of the accepted entry, with the rules of the `trama.toml` of `BASE`. When it refuses, it explains why on standard error and exits with code 1.
- **`trama journal list [--from YYYY-MM-DD] [--day YYYY-MM-DD]`** lists the entries as JSON (id, day, time, title, path and, for those with a header, `by`, `key` and `fixes`), by day and time. `--from` and `--day` do not go together.
- **`trama journal show ID...`** shows one or more entries by id, in the order requested, in whatever file they are, each after a line with the id and the path. If any id does not exist, nothing is shown and the error lists the missing ones.

All of them accept `--root` before the group (`trama --root ../other journal show ...`), and the default is the current directory. A root without `trama.toml` or without `memory/journal` is an error, never an empty Journal. What a machine reads comes out as one-line JSON; `show` comes out as text. Every refusal goes to standard error, with code 1 (or 2, when the problem is in the call itself). In a checkout of this repository, run it with `uv run trama ...`.
