"""Excerpts share the budget, land on the matched passage and keep exact line ranges."""

from trama.memory.records import Record
from trama.memory.search import Evidence, render_evidence, search

BUDGET = 3500


def record(key: str, lines: list[str], first: int = 1) -> Record:
    return Record(
        key, "L3", f"memory/journal/{key}.md", first, first + len(lines) - 1, "\n".join(lines)
    )


def filler(n: int, word: str = "text") -> list[str]:
    return [f"Line {i} with the common {word} filler to take up space." for i in range(n)]


def assert_cited(hit: Evidence, source: Record) -> None:
    """Every excerpt line is the source line at the cited position (cropped lines excepted)."""
    lines = source.text.split("\n")
    excerpt = hit.text.split("\n")
    assert len(excerpt) == hit.last - hit.first + 1
    for offset, line in enumerate(excerpt):
        original = lines[hit.first - source.first + offset]
        assert line == original or line.strip("…") in original


def test_long_first_hit_does_not_starve_the_others() -> None:
    count = 4
    records = [record(f"r{i}", ["## Screw", *filler(150)]) for i in range(count)]
    hits = render_evidence(records, limit=count, budget=BUDGET, terms=["screw"])
    assert len(hits) == count
    long_enough = 500
    assert all(len(hit.text) > long_enough for hit in hits)
    assert sum(len(hit.text) for hit in hits) <= BUDGET
    for hit, source in zip(hits, records, strict=True):
        assert_cited(hit, source)


def test_short_hits_leave_room_for_long_ones() -> None:
    short = record("short", ["## Lighthouse", "Blue lighthouse."])
    long = record("long", ["## Lighthouse", *filler(150, "lighthouse")])
    hits = render_evidence([short, long], limit=4, budget=BUDGET, terms=["lighthouse"])
    assert hits[0].text == short.text
    assert len(hits[1].text) > BUDGET // 2


def test_excerpt_moves_to_the_rare_term_deep_in_the_record() -> None:
    lines = [
        "## A long day",
        *filler(120),
        "The flytrap closed its leaf at the second touch.",
        *filler(40),
    ]
    source = record("day", lines, first=10)
    [hit] = render_evidence([source], limit=4, budget=900, terms=["a", "flytrap", "the"])
    assert "flytrap" in hit.text
    assert hit.first > source.first
    assert_cited(hit, source)


def test_excerpt_keeps_the_heading_when_the_match_fits() -> None:
    source = record("day", ["## Flytrap", "First touch.", "Second touch.", *filler(80)])
    [hit] = render_evidence([source], limit=4, budget=900, terms=["touch"])
    assert hit.first == source.first
    assert hit.text.startswith("## Flytrap")


def test_overlong_line_is_cropped_around_the_term() -> None:
    paragraph = " ".join(["word"] * 400 + ["Screw"] + ["word"] * 400)
    source = record("day", ["## Title", paragraph], first=7)
    budget = 600
    [hit] = render_evidence([source], limit=4, budget=budget, terms=["screw"])
    assert "Screw" in hit.text
    assert hit.first == hit.last == source.first + 1
    assert hit.text.startswith("…") and hit.text.endswith("…")
    assert len(hit.text) <= budget


def test_accents_and_case_do_not_hide_the_match() -> None:
    source = record("day", [*filler(100), "We met at the NAÏVE CAFÉ before leaving.", *filler(100)])
    [hit] = render_evidence([source], limit=4, budget=700, terms=["cafe"])
    assert "CAFÉ" in hit.text


def test_search_passes_the_query_terms() -> None:
    lines = [
        "## Day",
        *filler(150),
        "Does the sea squirt hoard vanadium in its blood?",
        *filler(20),
    ]
    records = {"day": record("day", lines)}
    [hit] = search("vanadium squirt", records)
    assert "squirt" in hit.text
    assert_cited(hit, records["day"])
