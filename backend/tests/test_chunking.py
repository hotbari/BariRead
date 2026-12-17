from app.services.chunking import MAX_CHUNK_CHARS, MAX_CHUNK_ITEMS, plan_chunks


def lengths(*sizes: int) -> list[tuple[int, int]]:
    return list(enumerate(sizes))


def test_zero_target_does_not_group() -> None:
    assert plan_chunks(lengths(10, 20, 30), 0) == [[0], [1], [2]]


def test_empty_input() -> None:
    assert plan_chunks([], 1200) == []


def test_short_paragraphs_are_grouped_within_limits() -> None:
    chunks = plan_chunks(lengths(*[100] * 30), 1200)
    assert [p for chunk in chunks for p in chunk] == list(range(30))
    assert all(len(chunk) <= MAX_CHUNK_ITEMS for chunk in chunks)
    assert len(chunks) < 30


def test_chunk_chars_stay_under_limit_and_order_is_kept() -> None:
    sizes = [700, 900, 400, 1500, 300, 800, 600, 1900, 50, 50]
    items = lengths(*sizes)
    chunks = plan_chunks(items, 1200)
    assert [p for chunk in chunks for p in chunk] == list(range(len(sizes)))
    for chunk in chunks:
        assert len(chunk) == 1 or sum(sizes[p] for p in chunk) <= MAX_CHUNK_CHARS


def test_paragraph_over_limit_stays_alone() -> None:
    chunks = plan_chunks(lengths(100, MAX_CHUNK_CHARS + 1, 100), 1200)
    assert [1] in chunks


def test_non_consecutive_segment_indexes_are_not_grouped() -> None:
    assert plan_chunks([(0, 100), (2, 100), (3, 100)], 1200) == [[0], [1, 2]]
