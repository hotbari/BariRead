"""학습 통계 API(GET /stats/summary)를 실제 Postgres로 검증한다.

시각은 get_now 의존성을 덮어 고정한다. 단어·복습·독서 세션은 경계 시각을 정확히 두려고 DB에 직접
넣는다.
"""

import json
import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta, timezone
from typing import Any

import psycopg
import pytest

from app.api.common import get_now
from app.services.stats import week_bounds
from scripts.export_openapi import SNAPSHOT_FILE
from tests.conftest import Api
from tests.test_ai_api import make_document
from tests.tokens import user_headers

SUMMARY = "/api/v1/stats/summary"

# 2026-12-16은 수요일이다. 이번 주는 12-14(월) 00:00 UTC부터 12-21(월) 00:00 UTC 전까지다.
NOW = datetime(2026, 12, 16, 10, 0, tzinfo=UTC)
WEEK_START = datetime(2026, 12, 14, tzinfo=UTC)
WEEK_END = datetime(2026, 12, 21, tzinfo=UTC)


@pytest.fixture
def alice() -> uuid.UUID:
    return uuid.uuid4()


@pytest.fixture
def bob() -> uuid.UUID:
    return uuid.uuid4()


class Clock:
    def __init__(self) -> None:
        self.now = NOW


@pytest.fixture
def clock(api: Api) -> Iterator[Clock]:
    fixed = Clock()
    api.app.dependency_overrides[get_now] = lambda: fixed.now
    yield fixed
    api.app.dependency_overrides.pop(get_now, None)


def add_word(api: Api, user: uuid.UUID, term: str, status: str = "NEW") -> str:
    with psycopg.connect(api.dsn, autocommit=True) as conn:
        conn.execute(
            "INSERT INTO users (id, email) VALUES (%s, 'r@example.com') ON CONFLICT DO NOTHING",
            (user,),
        )
        return str(
            conn.execute(
                "INSERT INTO vocabulary (user_id, term, lemma, normalized_lemma, status, "
                "next_review_at) VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
                (user, term, term, term.lower(), status, NOW),
            ).fetchone()[0]
        )


def add_reviews(api: Api, vocabulary_id: str, *reviews: tuple[str, datetime]) -> None:
    with psycopg.connect(api.dsn, autocommit=True) as conn:
        for rating, reviewed_at in reviews:
            conn.execute(
                "INSERT INTO vocabulary_reviews (vocabulary_id, rating, reviewed_at, "
                "next_review_at, interval_days) VALUES (%s, %s, %s, %s, 1)",
                (vocabulary_id, rating, reviewed_at, reviewed_at + timedelta(days=1)),
            )


def add_reading_sessions(api: Api, user: uuid.UUID, document_id: str, count: int) -> None:
    with psycopg.connect(api.dsn, autocommit=True) as conn:
        for _ in range(count):
            conn.execute(
                "INSERT INTO reading_sessions (user_id, document_id) VALUES (%s, %s)",
                (user, document_id),
            )


def summary(api: Api, user: uuid.UUID) -> dict[str, Any]:
    response = api.client.get(SUMMARY, headers=user_headers(user))
    assert response.status_code == 200, response.text
    return response.json()


def at(value: str) -> datetime:
    return datetime.fromisoformat(value)


def test_summary_counts_only_own_data(
    api: Api, alice: uuid.UUID, bob: uuid.UUID, clock: Clock
) -> None:
    river = add_word(api, alice, "river", "LEARNING")
    bridge = add_word(api, alice, "bridge", "NEW")
    add_word(api, alice, "dusk", "MASTERED")
    storm = add_word(api, alice, "storm", "LEARNING")
    last_week = WEEK_START - timedelta(days=2)
    add_reviews(api, river, ("AGAIN", last_week), ("AGAIN", NOW), ("GOOD", NOW))
    add_reviews(api, bridge, ("AGAIN", NOW - timedelta(hours=1)), ("EASY", WEEK_START))
    add_reviews(api, storm, ("HARD", last_week), ("AGAIN", last_week))
    first_doc, _ = make_document(api, alice)
    second_doc, _ = make_document(api, alice)
    add_reading_sessions(api, alice, first_doc, 2)
    add_reading_sessions(api, alice, second_doc, 1)
    # 다른 사용자의 단어·복습·독서 세션은 섞이지 않는다.
    bob_word = add_word(api, bob, "river", "MASTERED")
    add_reviews(api, bob_word, *[("AGAIN", NOW)] * 5, ("GOOD", NOW))
    bob_doc, _ = make_document(api, bob)
    add_reading_sessions(api, bob, bob_doc, 4)

    result = summary(api, alice)

    assert at(result["as_of"]) == NOW
    assert result["vocabulary"] == {
        "total": 4,
        "by_status": {"NEW": 1, "LEARNING": 2, "MASTERED": 1},
    }
    week = result["reviews_this_week"]
    assert (at(week["week_start"]), at(week["week_end"])) == (WEEK_START, WEEK_END)
    # 이번 주: river AGAIN·GOOD, bridge AGAIN·EASY. 성공은 GOOD·EASY 둘.
    assert (week["review_count"], week["success_count"], week["success_rate"]) == (4, 2, 0.5)
    assert result["reading"] == {"documents_read": 2, "session_count": 3}
    # AGAIN 횟수는 기간과 상관없이 센다. 같으면 단어 순.
    assert result["frequently_missed"] == [
        {"vocabulary_id": river, "term": "river", "again_count": 2},
        {"vocabulary_id": bridge, "term": "bridge", "again_count": 1},
        {"vocabulary_id": storm, "term": "storm", "again_count": 1},
    ]

    bob_result = summary(api, bob)
    assert bob_result["vocabulary"]["total"] == 1
    assert bob_result["reviews_this_week"]["review_count"] == 6
    assert bob_result["reading"] == {"documents_read": 1, "session_count": 4}
    assert [w["vocabulary_id"] for w in bob_result["frequently_missed"]] == [bob_word]

    # 단어를 지우면 그 복습 기록도 지워져 통계에서 빠진다.
    response = api.client.delete(f"/api/v1/vocabulary/{river}", headers=user_headers(alice))
    assert response.status_code == 204
    after = summary(api, alice)
    assert after["vocabulary"]["total"] == 3
    assert after["reviews_this_week"]["review_count"] == 2
    assert [w["term"] for w in after["frequently_missed"]] == ["bridge", "storm"]


def test_week_starts_on_monday_utc(api: Api, alice: uuid.UUID, clock: Clock) -> None:
    word = add_word(api, alice, "river")
    sunday_night = WEEK_START - timedelta(microseconds=1)
    add_reviews(api, word, ("GOOD", sunday_night), ("AGAIN", WEEK_START))

    clock.now = WEEK_START
    week = summary(api, alice)["reviews_this_week"]
    assert at(week["week_start"]) == WEEK_START
    # 일요일 23:59:59.999999 UTC의 평가는 지난주다.
    assert (week["review_count"], week["success_count"], week["success_rate"]) == (1, 0, 0.0)

    clock.now = sunday_night
    week = summary(api, alice)["reviews_this_week"]
    assert at(week["week_start"]) == WEEK_START - timedelta(days=7)
    assert at(week["week_end"]) == WEEK_START
    assert (week["review_count"], week["success_count"], week["success_rate"]) == (1, 1, 1.0)


def test_week_bounds_use_utc_not_local_offset() -> None:
    # 한국 시각 월요일 08:00은 UTC로 일요일 23:00이므로 아직 지난주다.
    kst = timezone(timedelta(hours=9))
    assert week_bounds(datetime(2026, 12, 14, 8, 0, tzinfo=kst)) == (
        WEEK_START - timedelta(days=7),
        WEEK_START,
    )
    assert week_bounds(datetime(2026, 12, 20, 23, 59, 59, tzinfo=UTC)) == (WEEK_START, WEEK_END)


def test_new_user_gets_zeros(api: Api, alice: uuid.UUID, clock: Clock) -> None:
    result = summary(api, alice)
    assert result["vocabulary"] == {
        "total": 0,
        "by_status": {"NEW": 0, "LEARNING": 0, "MASTERED": 0},
    }
    week = result["reviews_this_week"]
    assert (week["review_count"], week["success_count"], week["success_rate"]) == (0, 0, None)
    assert result["reading"] == {"documents_read": 0, "session_count": 0}
    assert result["frequently_missed"] == []


def test_frequently_missed_is_capped_by_setting(
    make_api: Callable[..., Api], alice: uuid.UUID
) -> None:
    api = make_api(stats_missed_words_limit=2)
    api.app.dependency_overrides[get_now] = lambda: NOW
    for term, misses in (("a", 1), ("b", 3), ("c", 2), ("d", 0)):
        word = add_word(api, alice, term)
        add_reviews(api, word, *[("AGAIN", NOW)] * misses, ("GOOD", NOW))

    missed = summary(api, alice)["frequently_missed"]

    assert [(w["term"], w["again_count"]) for w in missed] == [("b", 3), ("c", 2)]


def test_requires_authentication(api: Api) -> None:
    assert api.client.get(SUMMARY).status_code == 401


def test_openapi_snapshot_fixes_stats_and_personalized_examples_contract() -> None:
    # web(insights-ui)과의 계약: 경로·메서드·요청·응답·오류 스키마가 스냅샷에 있다.
    snapshot = json.loads(SNAPSHOT_FILE.read_text(encoding="utf-8"))
    paths = snapshot["paths"]
    schemas = snapshot["components"]["schemas"]

    def ref(content: dict[str, Any]) -> str:
        return content["content"]["application/json"]["schema"]["$ref"]

    stats = paths["/api/v1/stats/summary"]["get"]
    assert ref(stats["responses"]["200"]).endswith("/StatsSummary")
    assert set(schemas["StatsSummary"]["required"]) == {
        "as_of",
        "vocabulary",
        "reviews_this_week",
        "reading",
        "frequently_missed",
    }
    assert set(schemas["VocabularyStatusCounts"]["required"]) == {"NEW", "LEARNING", "MASTERED"}
    assert set(schemas["WeeklyReviewStats"]["required"]) == {
        "week_start",
        "week_end",
        "review_count",
        "success_count",
        "success_rate",
    }
    assert set(schemas["ReadingStats"]["required"]) == {"documents_read", "session_count"}
    assert set(schemas["MissedWordRead"]["required"]) == {"vocabulary_id", "term", "again_count"}

    examples = paths["/api/v1/ai/personalized-examples"]["post"]
    assert ref(examples["requestBody"]).endswith("/PersonalizedExamplesRequest")
    assert ref(examples["responses"]["200"]).endswith("/PersonalizedExamplesRead")
    assert {"404", "422", "429", "502", "503", "504"} <= set(examples["responses"])
    assert ref(examples["responses"]["429"]).endswith("/AIDailyLimitDetail")
    assert ref(examples["responses"]["503"]).endswith("/AIErrorDetail")
    assert schemas["PersonalizedExamplesRequest"]["required"] == ["vocabulary_id"]
    read = schemas["PersonalizedExamplesRead"]
    assert set(read["properties"]) == {
        "vocabulary_id",
        "term",
        "lemma",
        "examples",
        "contexts_used",
        "ai_generated",
        "cached",
        "model",
    }
    assert read["properties"]["ai_generated"]["default"] is True
    assert set(schemas["PersonalizedExample"]["required"]) == {"sentence", "translation"}
