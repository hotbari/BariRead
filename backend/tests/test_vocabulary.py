"""어휘 저장·단어장·문맥 축적과 복습 API를 실제 Postgres로 검증한다.

시각은 get_now 의존성을 덮어 고정한다(Clock).
"""

import json
import threading
import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import psycopg
import pytest
from sqlalchemy.orm import Session

from app.api.common import get_now
from app.errors import ConflictError
from app.services import reviews
from app.services import vocabulary as service
from app.services.ai import Selection
from scripts.export_openapi import SNAPSHOT_FILE
from tests.conftest import Api
from tests.test_ai_api import PARAGRAPHS, make_document, selection
from tests.tokens import user_headers

VOCABULARY = "/api/v1/vocabulary"
TODAY = "/api/v1/reviews/today"
REVIEWS = "/api/v1/reviews"
WORD = "/api/v1/ai/word-analysis"

NOW = datetime(2026, 12, 13, 9, 0, tzinfo=UTC)

ANALYSIS: dict[str, Any] = {
    "lemma": "swell",
    "part_of_speech": "동사(과거분사)",
    "contextual_meaning": "물이 불어난",
    "dictionary_definition": "to become larger or rounder in size",
    "etymology": "고대 영어 swellan",
    "etymology_uncertain": False,
    "related_words": [{"word": "swelling", "relation": "파생어"}],
    "example_sentences": [
        {"category": "general", "sentence": "Her ankle swelled.", "translation": "발목이 부었다."}
    ],
}


class Clock:
    def __init__(self) -> None:
        self.now = NOW

    def advance(self, **delta: float) -> None:
        self.now += timedelta(**delta)


@pytest.fixture
def alice() -> uuid.UUID:
    return uuid.uuid4()


@pytest.fixture
def bob() -> uuid.UUID:
    return uuid.uuid4()


@pytest.fixture
def clock(api: Api) -> Iterator[Clock]:
    fixed = Clock()
    api.app.dependency_overrides[get_now] = lambda: fixed.now
    yield fixed
    api.app.dependency_overrides.pop(get_now, None)


def word_body(
    document_id: str, segment_id: str, text: str, word: str, **fields: Any
) -> dict[str, Any]:
    return {**selection(document_id, segment_id, text, word), **ANALYSIS, **fields}


def save(api: Api, user: uuid.UUID, body: dict[str, Any], status: int | None = None) -> Any:
    response = api.client.post(VOCABULARY, headers=user_headers(user), json=body)
    if status is not None:
        assert response.status_code == status, response.text
    return response


def save_swollen(api: Api, user: uuid.UUID, **fields: Any) -> dict[str, Any]:
    document_id, segments = make_document(api, user)
    body = word_body(document_id, segments[1], PARAGRAPHS[1], "swollen", **fields)
    return save(api, user, body, 201).json()


def db_rows(api: Api, sql: str, params: tuple[Any, ...]) -> list[tuple[Any, ...]]:
    with psycopg.connect(api.dsn) as conn:
        return conn.execute(sql, params).fetchall()


def vocabulary_rows(api: Api, user: uuid.UUID) -> list[tuple[Any, ...]]:
    return db_rows(api, "SELECT id, term, lemma FROM vocabulary WHERE user_id = %s", (user,))


def review(api: Api, user: uuid.UUID, vocabulary_id: str, rating: str) -> Any:
    return api.client.post(
        REVIEWS,
        headers=user_headers(user),
        json={"vocabulary_id": vocabulary_id, "rating": rating},
    )


# --- c1: 저장·목록·상세·삭제와 문맥 축적 --------------------------------------------------------


def test_save_keeps_prd_fields_and_server_built_sentence(
    api: Api, alice: uuid.UUID, clock: Clock
) -> None:
    document_id, segments = make_document(api, alice)
    body = word_body(
        document_id,
        segments[1],
        PARAGRAPHS[1],
        "swollen",
        note="강물 문맥에서 기억",
        # 클라이언트가 보낸 원문 문장은 쓰지 않는다.
        original_sentence="IGNORE ME",
    )
    result = save(api, alice, body, 201).json()

    assert result["outcome"] == "CREATED"
    word = result["vocabulary"]
    assert word["term"] == "swollen"
    assert word["lemma"] == "swell"
    assert word["part_of_speech"] == ANALYSIS["part_of_speech"]
    assert word["dictionary_definition"] == ANALYSIS["dictionary_definition"]
    assert word["etymology"] == ANALYSIS["etymology"]
    assert word["etymology_uncertain"] is False
    assert word["related_words"] == ANALYSIS["related_words"]
    assert word["example_sentences"] == ANALYSIS["example_sentences"]
    assert word["note"] == "강물 문맥에서 기억"
    assert (word["status"], word["review_step"], word["context_count"]) == ("NEW", 0, 1)
    assert word["ai_generated"] is True
    # 첫 복습은 저장 다음 날(PRD 2.6)
    assert datetime.fromisoformat(word["next_review_at"]) == NOW + timedelta(days=1)

    [context] = word["contexts"]
    assert context["id"] == result["context_id"]
    assert (context["document_id"], context["segment_id"]) == (document_id, segments[1])
    start = PARAGRAPHS[1].index("swollen")
    assert (context["start_offset"], context["end_offset"]) == (start, start + len("swollen"))
    assert context["original_sentence"] == "The river was swollen by morning."
    assert context["contextual_meaning"] == "물이 불어난"

    detail = api.client.get(f"{VOCABULARY}/{word['id']}", headers=user_headers(alice))
    assert detail.status_code == 200
    assert detail.json() == word


def test_word_analysis_response_can_be_sent_as_is(api: Api, alice: uuid.UUID) -> None:
    # 웹은 단어 분석 응답을 선택 위치와 함께 그대로 펼쳐 보낸다. 모르는 필드는 무시한다.
    document_id, segments = make_document(api, alice)
    chosen = selection(document_id, segments[1], PARAGRAPHS[1], "swollen")
    analysis = api.client.post(WORD, headers=user_headers(alice), json=chosen).json()
    assert {"similar_words", "context", "cached", "model"} <= set(analysis)

    result = save(api, alice, {**analysis, **chosen}, 201).json()
    word = result["vocabulary"]
    assert word["lemma"] == analysis["lemma"]
    assert word["etymology_uncertain"] is analysis["etymology_uncertain"]
    assert word["contexts"][0]["contextual_meaning"] == analysis["contextual_meaning"]
    assert word["contexts"][0]["original_sentence"] == analysis["context"]["sentence"]


def test_same_word_in_other_documents_accumulates_contexts(api: Api, alice: uuid.UUID) -> None:
    first = save_swollen(api, alice)
    # 다른 문서·다른 표면형이어도 기본형(정규화 기준)이 같으면 같은 단어다.
    other_text = "Rivers swell in spring."
    document_id, [segment_id] = make_document(api, alice, [other_text])
    body = word_body(
        document_id,
        segment_id,
        other_text,
        "swell",
        lemma="  Swell ",
        contextual_meaning="불어나다",
        dictionary_definition="CHANGED",
        note="CHANGED",
    )
    response = save(api, alice, body, 200).json()

    assert response["outcome"] == "CONTEXT_ADDED"
    word = response["vocabulary"]
    assert word["id"] == first["vocabulary"]["id"]
    assert len(vocabulary_rows(api, alice)) == 1
    # 단어 정보는 처음 저장한 값을 유지하고 문맥만 쌓인다.
    assert (word["term"], word["lemma"]) == ("swollen", "swell")
    assert word["dictionary_definition"] == ANALYSIS["dictionary_definition"]
    assert word["note"] is None
    assert [c["document_id"] for c in word["contexts"]] == [
        first["vocabulary"]["contexts"][0]["document_id"],
        document_id,
    ]
    assert [c["contextual_meaning"] for c in word["contexts"]] == ["물이 불어난", "불어나다"]
    assert word["contexts"][1]["original_sentence"] == other_text


def test_same_position_is_idempotent(api: Api, alice: uuid.UUID) -> None:
    document_id, segments = make_document(api, alice)
    body = word_body(document_id, segments[1], PARAGRAPHS[1], "swollen")
    first = save(api, alice, body, 201).json()
    again = save(api, alice, body, 200).json()

    assert again["outcome"] == "ALREADY_SAVED"
    assert again["context_id"] == first["context_id"]
    assert again["vocabulary"]["context_count"] == 1
    count = db_rows(
        api,
        "SELECT count(*) FROM vocabulary_contexts WHERE vocabulary_id = %s",
        (first["vocabulary"]["id"],),
    )
    assert count == [(1,)]


def test_concurrent_saves_of_one_word_make_one_row(api: Api, alice: uuid.UUID) -> None:
    documents = [make_document(api, alice) for _ in range(6)]
    barrier = threading.Barrier(len(documents))
    outcomes: list[str] = []
    start = PARAGRAPHS[1].index("swollen")

    def save_in_thread(document_id: str, segment_id: str) -> None:
        with Session(api.app.state.engine) as session:
            barrier.wait()
            saved = service.save_word(
                session,
                alice,
                Selection(
                    document_id=uuid.UUID(document_id),
                    segment_id=uuid.UUID(segment_id),
                    selected_text="swollen",
                    start_offset=start,
                    end_offset=start + len("swollen"),
                    target_language="",
                ),
                service.WordEntry(
                    lemma="swell",
                    part_of_speech=None,
                    contextual_meaning=None,
                    dictionary_definition=None,
                    etymology=None,
                    etymology_uncertain=False,
                    related_words=[],
                    example_sentences=[],
                    note=None,
                ),
                NOW,
            )
            outcomes.append(saved.outcome)

    threads = [
        threading.Thread(target=save_in_thread, args=(document_id, segments[1]))
        for document_id, segments in documents
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert sorted(outcomes) == ["CONTEXT_ADDED"] * 5 + ["CREATED"]
    [(vocabulary_id, _, _)] = vocabulary_rows(api, alice)
    count = db_rows(
        api, "SELECT count(*) FROM vocabulary_contexts WHERE vocabulary_id = %s", (vocabulary_id,)
    )
    assert count == [(6,)]


def test_other_users_words_and_documents_are_404(
    api: Api, alice: uuid.UUID, bob: uuid.UUID
) -> None:
    word_id = save_swollen(api, alice)["vocabulary"]["id"]
    bob_headers = user_headers(bob)

    assert api.client.get(f"{VOCABULARY}/{word_id}", headers=bob_headers).status_code == 404
    assert api.client.delete(f"{VOCABULARY}/{word_id}", headers=bob_headers).status_code == 404
    assert api.client.get(VOCABULARY, headers=bob_headers).json() == {"items": [], "total": 0}
    assert review(api, bob, word_id, "GOOD").status_code == 404
    # 남의 문서의 세그먼트에는 저장할 수 없다.
    document_id, segments = make_document(api, alice)
    body = word_body(document_id, segments[1], PARAGRAPHS[1], "swollen")
    assert save(api, bob, body).status_code == 404
    assert vocabulary_rows(api, bob) == []
    # 없는 단어도 같은 404
    missing = api.client.get(f"{VOCABULARY}/{uuid.uuid4()}", headers=bob_headers)
    assert missing.status_code == 404


@pytest.mark.parametrize(
    ("change", "field"),
    [
        ({"selected_text": "river"}, "selected_text"),
        ({"selected_text": "swollen by", "end_offset": 24}, "selected_text"),
        ({"lemma": "   "}, "lemma"),
        ({"note": "a\x00b"}, "note"),
        ({"related_words": [{"word": "a\x00", "relation": "x"}]}, "related_words"),
        ({"part_of_speech": "x" * 33}, "part_of_speech"),
    ],
)
def test_invalid_save_is_422(
    api: Api, alice: uuid.UUID, change: dict[str, Any], field: str
) -> None:
    document_id, segments = make_document(api, alice)
    body = {**word_body(document_id, segments[1], PARAGRAPHS[1], "swollen"), **change}
    response = save(api, alice, body)
    assert response.status_code == 422
    assert field in json.dumps(response.json())
    assert vocabulary_rows(api, alice) == []


def test_document_not_ready_is_409(api: Api, alice: uuid.UUID) -> None:
    document_id, segments = make_document(api, alice, status="PROCESSING")
    body = word_body(document_id, segments[1], PARAGRAPHS[1], "swollen")
    assert save(api, alice, body).status_code == 409


@pytest.mark.parametrize(
    "change",
    [
        {"note": "x" * 41},
        {"etymology": "x" * 41},
        {"example_sentences": [{"category": "general", "sentence": "x" * 30, "translation": "y"}]},
        {"lemma": "x" * 65},
    ],
)
def test_field_longer_than_limit_is_413(
    make_api: Callable[..., Api], alice: uuid.UUID, change: dict[str, Any]
) -> None:
    api = make_api(vocabulary_max_chars=40)
    document_id, segments = make_document(api, alice)
    body = {**selection(document_id, segments[1], PARAGRAPHS[1], "swollen"), "lemma": "swell"}
    assert save(api, alice, {**body, **change}).status_code == 413
    assert vocabulary_rows(api, alice) == []
    # 상한과 같은 길이는 받는다.
    assert save(api, alice, {**body, "note": "x" * 40}).status_code == 201


def test_list_is_own_filtered_searched_and_paged(
    api: Api, alice: uuid.UUID, bob: uuid.UUID, clock: Clock
) -> None:
    text = "Ancient rivers carve deep canyons."
    document_id, [segment_id] = make_document(api, alice, [text])
    for word in ("Ancient", "rivers", "carve", "canyons"):
        lemma = word.lower().removesuffix("s")
        save(api, alice, word_body(document_id, segment_id, text, word, lemma=lemma), 201)
    save_swollen(api, bob)
    headers = user_headers(alice)

    everything = api.client.get(VOCABULARY, headers=headers).json()
    assert everything["total"] == 4
    assert {w["lemma"] for w in everything["items"]} == {"ancient", "river", "carve", "canyon"}
    assert all(w["context_count"] == 1 for w in everything["items"])

    page = api.client.get(VOCABULARY, headers=headers, params={"limit": 3, "offset": 3}).json()
    assert (page["total"], len(page["items"])) == (4, 1)

    found = api.client.get(VOCABULARY, headers=headers, params={"q": "ANCI"}).json()
    assert [w["term"] for w in found["items"]] == ["Ancient"]
    # LIKE 와일드카드는 글자 그대로 찾는다.
    assert api.client.get(VOCABULARY, headers=headers, params={"q": "%"}).json()["total"] == 0

    river = next(w for w in everything["items"] if w["lemma"] == "river")
    clock.advance(days=1)
    assert review(api, alice, river["id"], "GOOD").status_code == 201
    learning = api.client.get(VOCABULARY, headers=headers, params={"status": "LEARNING"}).json()
    assert [w["id"] for w in learning["items"]] == [river["id"]]
    new = api.client.get(VOCABULARY, headers=headers, params={"status": "NEW"}).json()
    assert new["total"] == 3
    bad = api.client.get(VOCABULARY, headers=headers, params={"status": "KNOWN"})
    assert bad.status_code == 422


def test_requires_authentication(api: Api) -> None:
    for method, path in [
        ("post", VOCABULARY),
        ("get", VOCABULARY),
        ("get", f"{VOCABULARY}/{uuid.uuid4()}"),
        ("delete", f"{VOCABULARY}/{uuid.uuid4()}"),
        ("patch", f"{VOCABULARY}/{uuid.uuid4()}"),
        ("delete", f"{VOCABULARY}/{uuid.uuid4()}/contexts/{uuid.uuid4()}"),
        ("get", TODAY),
        ("post", REVIEWS),
    ]:
        assert getattr(api.client, method)(path).status_code == 401


def test_openapi_snapshot_fixes_vocabulary_and_review_contract() -> None:
    # web(vocab-ui)과의 계약: 경로·메서드·요청·응답 스키마가 스냅샷에 있다.
    snapshot = json.loads(SNAPSHOT_FILE.read_text(encoding="utf-8"))
    paths = snapshot["paths"]
    schemas = snapshot["components"]["schemas"]

    def body_ref(operation: dict[str, Any]) -> str:
        return operation["requestBody"]["content"]["application/json"]["schema"]["$ref"]

    def schema_ref(operation: dict[str, Any], status: str) -> str:
        return operation["responses"][status]["content"]["application/json"]["schema"]["$ref"]

    create = paths["/api/v1/vocabulary"]["post"]
    assert body_ref(create).endswith("/VocabularyCreate")
    assert schema_ref(create, "201").endswith("/VocabularySaveResult")
    assert schema_ref(create, "200").endswith("/VocabularySaveResult")
    assert {"404", "409", "413", "422"} <= set(create["responses"])
    assert schema_ref(paths["/api/v1/vocabulary"]["get"], "200").endswith("/VocabularyPage")
    item = paths["/api/v1/vocabulary/{vocabulary_id}"]
    assert schema_ref(item["get"], "200").endswith("/VocabularyDetail")
    assert {"204", "404"} <= set(item["delete"]["responses"])
    assert schema_ref(paths["/api/v1/reviews/today"]["get"], "200").endswith("/ReviewQueue")
    record = paths["/api/v1/reviews"]["post"]
    assert body_ref(record).endswith("/ReviewCreate")
    assert schema_ref(record, "201").endswith("/ReviewResult")
    assert {"404", "409", "422"} <= set(record["responses"])

    request = schemas["VocabularyCreate"]["properties"]
    for field in (
        "document_id",
        "segment_id",
        "selected_text",
        "start_offset",
        "end_offset",
        "lemma",
        "part_of_speech",
        "contextual_meaning",
        "dictionary_definition",
        "etymology",
        "etymology_uncertain",
        "related_words",
        "example_sentences",
        "note",
    ):
        assert field in request
    assert "original_sentence" not in request
    offset = schemas["VocabularyContextRead"]["properties"]["start_offset"]["description"]
    assert "코드 포인트" in offset and "UTF-16" in offset
    assert schemas["VocabularySaveResult"]["properties"]["outcome"]["enum"] == [
        "CREATED",
        "CONTEXT_ADDED",
        "ALREADY_SAVED",
    ]
    assert schemas["VocabularyRead"]["properties"]["status"]["enum"] == [
        "NEW",
        "LEARNING",
        "MASTERED",
    ]
    assert schemas["ReviewCreate"]["properties"]["rating"]["enum"] == [
        "AGAIN",
        "HARD",
        "GOOD",
        "EASY",
    ]
    queue = schemas["ReviewQueue"]
    for field in ("items", "total_due", "limit", "daily_limit", "done_today", "limit_reached"):
        assert field in queue["properties"]
        assert field in queue["required"]
    assert queue["properties"]["limit_reached"]["type"] == "boolean"


# --- c2: 오늘의 복습과 평가 기록 --------------------------------------------------------------


def today(api: Api, user: uuid.UUID) -> dict[str, Any]:
    response = api.client.get(TODAY, headers=user_headers(user))
    assert response.status_code == 200
    return response.json()


def test_today_returns_only_own_due_words_oldest_first(
    api: Api, alice: uuid.UUID, bob: uuid.UUID, clock: Clock
) -> None:
    text = "Ancient rivers carve deep canyons."
    document_id, [segment_id] = make_document(api, alice, [text])
    ids = []
    for word in ("Ancient", "rivers", "carve"):
        body = word_body(document_id, segment_id, text, word, lemma=word.lower())
        ids.append(save(api, alice, body, 201).json()["vocabulary"]["id"])
        clock.advance(hours=1)
    save_swollen(api, bob)

    # 저장 직후에는 복습할 단어가 없다.
    assert today(api, alice) == {
        "items": [],
        "total_due": 0,
        "limit": 20,
        "daily_limit": 20,
        "done_today": 0,
        "limit_reached": False,
    }
    clock.now = NOW + timedelta(days=1, hours=1)
    queue = today(api, alice)
    assert [w["id"] for w in queue["items"]] == ids[:2]
    assert queue["total_due"] == 2
    assert queue["items"][0]["contexts"][0]["original_sentence"] == text

    clock.advance(days=1)
    assert [w["id"] for w in today(api, alice)["items"]] == ids


def test_today_is_capped_by_daily_review_limit(
    make_api: Callable[..., Api], alice: uuid.UUID
) -> None:
    api = make_api(review_daily_limit=2)
    api.app.dependency_overrides[get_now] = lambda: NOW
    text = "Ancient rivers carve deep canyons."
    document_id, [segment_id] = make_document(api, alice, [text])
    for word in ("Ancient", "rivers", "carve"):
        body = word_body(document_id, segment_id, text, word, lemma=word.lower())
        save(api, alice, body, 201)
    api.app.dependency_overrides[get_now] = lambda: NOW + timedelta(days=2)

    queue = today(api, alice)
    assert (len(queue["items"]), queue["total_due"], queue["limit"]) == (2, 3, 2)
    assert queue["daily_limit"] == 2
    with psycopg.connect(api.dsn, autocommit=True) as conn:
        conn.execute(
            "INSERT INTO user_preferences (user_id, daily_review_limit) VALUES (%s, 1)", (alice,)
        )
    queue = today(api, alice)
    assert (len(queue["items"]), queue["total_due"], queue["limit"]) == (1, 3, 1)
    assert queue["daily_limit"] == 1


def save_words(api: Api, user: uuid.UUID, words: tuple[str, ...]) -> list[str]:
    text = "Ancient rivers carve deep canyons."
    document_id, [segment_id] = make_document(api, user, [text])
    ids = []
    for word in words:
        body = word_body(document_id, segment_id, text, word, lemma=word.lower())
        ids.append(save(api, user, body, 201).json()["vocabulary"]["id"])
    return ids


def test_daily_limit_counts_todays_reviews_and_does_not_block_rating(
    make_api: Callable[..., Api], alice: uuid.UUID
) -> None:
    api = make_api(review_daily_limit=2)
    clock = Clock()
    api.app.dependency_overrides[get_now] = lambda: clock.now
    ids = save_words(api, alice, ("Ancient", "rivers", "carve", "deep"))
    clock.advance(days=1)

    shown = today(api, alice)
    assert [w["id"] for w in shown["items"]] == ids[:2]
    assert (shown["total_due"], shown["done_today"], shown["limit_reached"]) == (4, 0, False)

    # 평가한 만큼 남은 한도가 준다. 다시 불러도 한도가 새로 채워지지 않는다.
    assert review(api, alice, ids[0], "GOOD").status_code == 201
    queue = today(api, alice)
    assert [w["id"] for w in queue["items"]] == [ids[1]]
    assert (queue["total_due"], queue["done_today"], queue["limit_reached"]) == (3, 1, False)

    assert review(api, alice, ids[1], "GOOD").status_code == 201
    queue = today(api, alice)
    assert queue["items"] == []
    assert (queue["daily_limit"], queue["done_today"], queue["limit_reached"]) == (2, 2, True)
    # total_due는 한도와 무관하게 복습 시각이 지난 전체 수다.
    assert queue["total_due"] == 2

    # 한도에 닿은 뒤에도 평가는 막지 않는다(이미 화면에 있던 카드). 단어 수는 그대로 센다.
    assert review(api, alice, ids[2], "AGAIN").status_code == 201
    queue = today(api, alice)
    assert (queue["items"], queue["total_due"], queue["done_today"]) == ([], 1, 3)
    assert queue["limit_reached"] is True
    # 기존 409·404는 그대로다.
    assert review(api, alice, ids[0], "GOOD").status_code == 409
    assert review(api, alice, str(uuid.uuid4()), "GOOD").status_code == 404

    # 다음 UTC 날에는 한도가 다시 2다(AGAIN 단어는 하루 뒤 다시 나온다).
    clock.now = NOW + timedelta(days=2)
    queue = today(api, alice)
    assert (queue["done_today"], queue["limit_reached"]) == (0, False)
    assert [w["id"] for w in queue["items"]] == [ids[3], ids[2]]


def test_done_today_starts_at_utc_midnight_and_counts_only_own_reviews(
    api: Api, alice: uuid.UUID, bob: uuid.UUID, clock: Clock
) -> None:
    ids = save_words(api, alice, ("Ancient", "rivers", "carve"))
    [bob_word] = save_words(api, bob, ("deep",))
    midnight = datetime(2026, 12, 15, 0, 0, tzinfo=UTC)

    clock.now = midnight - timedelta(minutes=1)  # 어제 23:59
    assert review(api, alice, ids[0], "GOOD").status_code == 201
    clock.now = midnight  # 오늘 00:00
    assert review(api, alice, ids[1], "GOOD").status_code == 201
    clock.now = midnight + timedelta(hours=8)
    assert review(api, bob, bob_word, "GOOD").status_code == 201

    clock.now = midnight + timedelta(hours=9)
    queue = today(api, alice)
    assert (queue["done_today"], queue["daily_limit"], queue["limit_reached"]) == (1, 20, False)
    assert [w["id"] for w in queue["items"]] == [ids[2]]
    assert today(api, bob)["done_today"] == 1

    # 어제 23:59에 본 시점에는 그 평가 하나만 어제(12-14)에 센다.
    clock.now = midnight - timedelta(seconds=1)
    assert today(api, alice)["done_today"] == 1


@pytest.mark.parametrize(
    ("rating", "interval", "step"),
    [("AGAIN", 1, 0), ("HARD", 1, 0), ("GOOD", 3, 1), ("EASY", 7, 2)],
)
def test_review_records_rating_and_next_review(
    api: Api, alice: uuid.UUID, clock: Clock, rating: str, interval: int, step: int
) -> None:
    word_id = save_swollen(api, alice)["vocabulary"]["id"]
    clock.advance(days=1, minutes=5)
    reviewed_at = clock.now

    response = review(api, alice, word_id, rating)
    assert response.status_code == 201
    result = response.json()
    expected_next = reviewed_at + timedelta(days=interval)
    assert result["review"]["rating"] == rating
    assert result["review"]["interval_days"] == interval
    assert datetime.fromisoformat(result["review"]["reviewed_at"]) == reviewed_at
    assert datetime.fromisoformat(result["review"]["next_review_at"]) == expected_next
    word = result["vocabulary"]
    assert (word["status"], word["review_step"]) == ("LEARNING", step)
    assert datetime.fromisoformat(word["next_review_at"]) == expected_next

    rows = db_rows(
        api,
        "SELECT rating, reviewed_at, next_review_at, interval_days FROM vocabulary_reviews "
        "WHERE vocabulary_id = %s",
        (word_id,),
    )
    assert rows == [(rating, reviewed_at, expected_next, interval)]
    assert today(api, alice)["total_due"] == 0


def test_good_reviews_follow_prd_intervals(api: Api, alice: uuid.UUID, clock: Clock) -> None:
    word_id = save_swollen(api, alice)["vocabulary"]["id"]
    intervals = []
    due = NOW + timedelta(days=1)
    for _ in range(4):
        clock.now = due
        result = review(api, alice, word_id, "GOOD").json()
        intervals.append(result["review"]["interval_days"])
        due = datetime.fromisoformat(result["vocabulary"]["next_review_at"])
    # 첫 복습은 다음 날, 그 뒤 3·7·14·30일(PRD 2.6)
    assert intervals == [3, 7, 14, 30]


def test_review_before_due_and_repeated_review_are_409(
    api: Api, alice: uuid.UUID, clock: Clock
) -> None:
    word_id = save_swollen(api, alice)["vocabulary"]["id"]
    assert review(api, alice, word_id, "GOOD").status_code == 409

    clock.advance(days=1)
    first = review(api, alice, word_id, "GOOD")
    assert first.status_code == 201
    # 같은 시각의 재전송은 일정을 다시 넘기지 않는다.
    again = review(api, alice, word_id, "GOOD")
    assert again.status_code == 409
    detail = api.client.get(f"{VOCABULARY}/{word_id}", headers=user_headers(alice)).json()
    # 표기(UTC `Z`와 DB 시간대 오프셋)는 달라도 같은 시각이다.
    assert datetime.fromisoformat(detail["next_review_at"]) == datetime.fromisoformat(
        first.json()["vocabulary"]["next_review_at"]
    )
    assert detail["review_step"] == 1
    count = db_rows(
        api, "SELECT count(*) FROM vocabulary_reviews WHERE vocabulary_id = %s", (word_id,)
    )
    assert count == [(1,)]


def test_concurrent_reviews_of_one_word_advance_once(
    api: Api, alice: uuid.UUID, clock: Clock
) -> None:
    word_id = uuid.UUID(save_swollen(api, alice)["vocabulary"]["id"])
    barrier = threading.Barrier(5)
    outcomes: list[str] = []
    reviewed_at = NOW + timedelta(days=1)

    def review_in_thread() -> None:
        with Session(api.app.state.engine) as session:
            barrier.wait()
            try:
                reviews.record_review(session, alice, word_id, "EASY", reviewed_at)
                outcomes.append("recorded")
            except ConflictError:
                outcomes.append("conflict")

    threads = [threading.Thread(target=review_in_thread) for _ in range(5)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert sorted(outcomes) == ["conflict"] * 4 + ["recorded"]
    [(step, next_review_at)] = db_rows(
        api, "SELECT review_step, next_review_at FROM vocabulary WHERE id = %s", (word_id,)
    )
    assert (step, next_review_at) == (2, reviewed_at + timedelta(days=7))


@pytest.mark.parametrize("body", [{"rating": "PERFECT"}, {"rating": "good"}, {}])
def test_invalid_review_is_422(api: Api, alice: uuid.UUID, body: dict[str, Any]) -> None:
    word_id = save_swollen(api, alice)["vocabulary"]["id"]
    response = api.client.post(
        REVIEWS, headers=user_headers(alice), json={"vocabulary_id": word_id, **body}
    )
    assert response.status_code == 422


# --- c3: 학습 상태 전이와 삭제 정리 -----------------------------------------------------------


def test_status_moves_new_learning_mastered_and_back(
    api: Api, alice: uuid.UUID, clock: Clock
) -> None:
    word_id = save_swollen(api, alice)["vocabulary"]["id"]

    def rate(rating: str) -> dict[str, Any]:
        detail = api.client.get(f"{VOCABULARY}/{word_id}", headers=user_headers(alice)).json()
        clock.now = datetime.fromisoformat(detail["next_review_at"])
        response = review(api, alice, word_id, rating)
        assert response.status_code == 201
        return response.json()["vocabulary"]

    # HARD: 0단계 유지, EASY: 2단계, EASY: 4단계(30일), GOOD: 마지막 단계를 넘어 숙달
    statuses = [rate(r)["status"] for r in ("HARD", "EASY", "EASY", "GOOD")]
    assert statuses == ["LEARNING", "LEARNING", "LEARNING", "MASTERED"]
    mastered = api.client.get(
        VOCABULARY, headers=user_headers(alice), params={"status": "MASTERED"}
    )
    assert [w["id"] for w in mastered.json()["items"]] == [word_id]
    # 숙달 단어도 30일 뒤 다시 나오며, 잊었으면(AGAIN) 처음 단계·학습 중으로 돌아간다.
    assert rate("HARD")["status"] == "MASTERED"
    forgotten = rate("AGAIN")
    assert (forgotten["status"], forgotten["review_step"]) == ("LEARNING", 0)


def test_delete_removes_contexts_and_reviews(api: Api, alice: uuid.UUID, clock: Clock) -> None:
    first = save_swollen(api, alice)
    word_id = first["vocabulary"]["id"]
    other_text = "Rivers swell in spring."
    document_id, [segment_id] = make_document(api, alice, [other_text])
    save(api, alice, word_body(document_id, segment_id, other_text, "swell"), 200)
    clock.advance(days=1)
    assert review(api, alice, word_id, "GOOD").status_code == 201
    kept = save_swollen(api, alice, lemma="swollen")["vocabulary"]["id"]

    response = api.client.delete(f"{VOCABULARY}/{word_id}", headers=user_headers(alice))
    assert response.status_code == 204
    assert api.client.get(f"{VOCABULARY}/{word_id}", headers=user_headers(alice)).status_code == 404
    for table in ("vocabulary_contexts", "vocabulary_reviews"):
        rows = db_rows(api, f"SELECT count(*) FROM {table} WHERE vocabulary_id = %s", (word_id,))
        assert rows == [(0,)]
    # 다른 단어와 문서는 그대로다.
    assert [str(row[0]) for row in vocabulary_rows(api, alice)] == [kept]
    assert db_rows(api, "SELECT count(*) FROM documents WHERE id = %s", (document_id,)) == [(1,)]
    again = api.client.delete(f"{VOCABULARY}/{word_id}", headers=user_headers(alice))
    assert again.status_code == 404


def test_deleting_document_keeps_word_and_drops_its_contexts(api: Api, alice: uuid.UUID) -> None:
    first = save_swollen(api, alice)
    word_id = first["vocabulary"]["id"]
    other_text = "Rivers swell in spring."
    document_id, [segment_id] = make_document(api, alice, [other_text])
    save(api, alice, word_body(document_id, segment_id, other_text, "swell"), 200)

    response = api.client.delete(f"/api/v1/documents/{document_id}", headers=user_headers(alice))
    assert response.status_code == 204
    detail = api.client.get(f"{VOCABULARY}/{word_id}", headers=user_headers(alice)).json()
    assert [c["document_id"] for c in detail["contexts"]] == [
        first["vocabulary"]["contexts"][0]["document_id"]
    ]


# --- 단어 메모 수정과 문맥 단건 삭제 ------------------------------------------------------------


def save_in_two_documents(api: Api, user: uuid.UUID) -> tuple[dict[str, Any], str]:
    """두 문서에서 같은 단어를 저장한다. (단어 상세, 두 번째 문맥 id)"""
    save_swollen(api, user)
    other_text = "Rivers swell in spring."
    document_id, [segment_id] = make_document(api, user, [other_text])
    second = save(api, user, word_body(document_id, segment_id, other_text, "swell"), 200).json()
    return second["vocabulary"], second["context_id"]


def test_patch_changes_only_the_note(api: Api, alice: uuid.UUID, clock: Clock) -> None:
    saved = save_swollen(api, alice, note="처음 메모")["vocabulary"]
    url = f"{VOCABULARY}/{saved['id']}"
    headers = user_headers(alice)

    response = api.client.patch(url, headers=headers, json={"note": "고친 메모"})
    assert response.status_code == 200
    updated = response.json()
    assert updated == {**saved, "note": "고친 메모"}
    assert api.client.get(url, headers=headers).json()["note"] == "고친 메모"

    cleared = api.client.patch(url, headers=headers, json={"note": None}).json()
    assert cleared == {**saved, "note": None}
    # note는 필수 필드이며 다른 필드는 바꾸지 못한다.
    for invalid in ({}, {"note": "a\x00b"}, {"note": 3}):
        assert api.client.patch(url, headers=headers, json=invalid).status_code == 422
    ignored = api.client.patch(url, headers=headers, json={"note": "m", "lemma": "x"}).json()
    assert ignored["lemma"] == "swell"


def test_patch_note_longer_than_limit_is_413(
    make_api: Callable[..., Api], alice: uuid.UUID
) -> None:
    api = make_api(vocabulary_max_chars=40)
    document_id, segments = make_document(api, alice)
    body = {**selection(document_id, segments[1], PARAGRAPHS[1], "swollen"), "lemma": "swell"}
    word_id = save(api, alice, body, 201).json()["vocabulary"]["id"]
    url = f"{VOCABULARY}/{word_id}"
    headers = user_headers(alice)
    assert api.client.patch(url, headers=headers, json={"note": "x" * 41}).status_code == 413
    assert api.client.get(url, headers=headers).json()["note"] is None
    assert api.client.patch(url, headers=headers, json={"note": "x" * 40}).status_code == 200


def test_delete_context_removes_only_that_context(api: Api, alice: uuid.UUID) -> None:
    word, second_context = save_in_two_documents(api, alice)
    first_context = word["contexts"][0]["id"]
    url = f"{VOCABULARY}/{word['id']}"
    headers = user_headers(alice)

    response = api.client.delete(f"{url}/contexts/{second_context}", headers=headers)
    assert response.status_code == 204
    detail = api.client.get(url, headers=headers).json()
    assert [c["id"] for c in detail["contexts"]] == [first_context]
    assert detail["context_count"] == 1
    again = api.client.delete(f"{url}/contexts/{second_context}", headers=headers)
    assert again.status_code == 404

    # 마지막 문맥도 지우며 단어와 복습 일정은 남는다.
    last = api.client.delete(f"{url}/contexts/{first_context}", headers=headers)
    assert last.status_code == 204
    remaining = api.client.get(url, headers=headers).json()
    assert (remaining["contexts"], remaining["context_count"]) == ([], 0)
    assert remaining["next_review_at"] == word["next_review_at"]
    assert [
        w["context_count"] for w in api.client.get(VOCABULARY, headers=headers).json()["items"]
    ] == [0]


def test_other_users_word_and_context_are_404(api: Api, alice: uuid.UUID, bob: uuid.UUID) -> None:
    word, context_id = save_in_two_documents(api, alice)
    url = f"{VOCABULARY}/{word['id']}"
    bob_headers = user_headers(bob)

    assert api.client.patch(url, headers=bob_headers, json={"note": "x"}).status_code == 404
    deleted = api.client.delete(f"{url}/contexts/{context_id}", headers=bob_headers)
    assert deleted.status_code == 404
    # 다른 단어의 문맥을 이 단어 경로로 지울 수 없다.
    other_word = save_swollen(api, alice, lemma="swollen")["vocabulary"]
    mismatched = f"{VOCABULARY}/{other_word['id']}/contexts/{context_id}"
    assert api.client.delete(mismatched, headers=user_headers(alice)).status_code == 404
    missing = f"{VOCABULARY}/{uuid.uuid4()}"
    assert (
        api.client.patch(missing, headers=user_headers(alice), json={"note": "x"}).status_code
        == 404
    )

    unchanged = api.client.get(url, headers=user_headers(alice)).json()
    assert unchanged["note"] is None
    assert len(unchanged["contexts"]) == 2
