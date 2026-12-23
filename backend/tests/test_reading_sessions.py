"""독서 세션과 마지막 독서 위치 API를 실제 Postgres에서 검증한다."""

import uuid
from datetime import UTC, datetime, timedelta

import psycopg
import pytest

from tests.conftest import Api
from tests.tokens import user_headers

SESSIONS = "/api/v1/reading-sessions"


@pytest.fixture
def alice() -> uuid.UUID:
    return uuid.uuid4()


@pytest.fixture
def bob() -> uuid.UUID:
    return uuid.uuid4()


def create_document(api: Api, user_id: uuid.UUID) -> str:
    response = api.client.post(
        "/api/v1/documents",
        headers=user_headers(user_id),
        json={"url": f"https://example.com/{uuid.uuid4()}"},
    )
    assert response.status_code == 201
    return response.json()["id"]


def position_url(document_id: str) -> str:
    return f"/api/v1/documents/{document_id}/reading-position"


def test_create_and_update_reading_session(api: Api, alice: uuid.UUID) -> None:
    headers = user_headers(alice)
    document_id = create_document(api, alice)

    response = api.client.post(
        SESSIONS,
        headers=headers,
        json={"document_id": document_id, "last_position": {"segment_index": 3}},
    )
    assert response.status_code == 201
    created = response.json()
    assert created["document_id"] == document_id
    assert created["last_position"] == {"segment_index": 3}
    assert created["ended_at"] is None
    started_at = datetime.fromisoformat(created["started_at"])
    assert abs(datetime.now(UTC) - started_at) < timedelta(minutes=1)

    url = f"{SESSIONS}/{created['id']}"
    position = {"segment_index": 7, "page": 2, "offset": 0.5}
    response = api.client.patch(url, headers=headers, json={"last_position": position})
    assert response.status_code == 200
    assert response.json()["last_position"] == position
    assert response.json()["ended_at"] is None

    ended_at = (started_at + timedelta(minutes=30)).isoformat()
    response = api.client.patch(url, headers=headers, json={"ended_at": ended_at})
    assert response.status_code == 200
    body = response.json()
    assert datetime.fromisoformat(body["ended_at"]) == started_at + timedelta(minutes=30)
    # 보내지 않은 last_position은 그대로다.
    assert body["last_position"] == position

    with psycopg.connect(api.dsn) as conn:
        row = conn.execute(
            "SELECT user_id, last_position FROM reading_sessions WHERE id = %s", (created["id"],)
        ).fetchone()
    assert row == (alice, position)


def test_session_without_position(api: Api, alice: uuid.UUID) -> None:
    document_id = create_document(api, alice)
    response = api.client.post(
        SESSIONS, headers=user_headers(alice), json={"document_id": document_id}
    )
    assert response.status_code == 201
    assert response.json()["last_position"] is None


def test_ended_at_before_started_at_is_422(api: Api, alice: uuid.UUID) -> None:
    headers = user_headers(alice)
    created = api.client.post(
        SESSIONS, headers=headers, json={"document_id": create_document(api, alice)}
    ).json()
    started_at = datetime.fromisoformat(created["started_at"])
    response = api.client.patch(
        f"{SESSIONS}/{created['id']}",
        headers=headers,
        json={"ended_at": (started_at - timedelta(seconds=1)).isoformat()},
    )
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "ended_at"]


@pytest.mark.parametrize(
    "body",
    [
        {"ended_at": "2026-12-11T10:00:00"},  # 시간대 없는 시각
        {"last_position": [1, 2]},  # JSON 객체가 아님
        {"last_position": "page 3"},
        # NUL 문자는 jsonb에 저장할 수 없다(값, 키, 중첩 값 모두).
        {"last_position": {"segment_index": 1, "note": "a\x00b"}},
        {"last_position": {"a\x00": 1}},
        {"last_position": {"items": [{"text": "\x00"}]}},
    ],
)
def test_update_rejects_invalid_values(api: Api, alice: uuid.UUID, body: dict) -> None:
    headers = user_headers(alice)
    created = api.client.post(
        SESSIONS, headers=headers, json={"document_id": create_document(api, alice)}
    ).json()
    response = api.client.patch(f"{SESSIONS}/{created['id']}", headers=headers, json=body)
    assert response.status_code == 422


def test_create_rejects_nul_in_last_position(api: Api, alice: uuid.UUID) -> None:
    response = api.client.post(
        SESSIONS,
        headers=user_headers(alice),
        json={"document_id": create_document(api, alice), "last_position": {"k": "\x00"}},
    )
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "last_position"]


def test_reading_position_is_latest_recorded_position(api: Api, alice: uuid.UUID) -> None:
    headers = user_headers(alice)
    document_id = create_document(api, alice)
    other_document_id = create_document(api, alice)

    response = api.client.get(position_url(document_id), headers=headers)
    assert response.status_code == 200
    assert response.json() == {"last_position": None}

    first = api.client.post(
        SESSIONS,
        headers=headers,
        json={"document_id": document_id, "last_position": {"segment_index": 1}},
    ).json()
    api.client.patch(
        f"{SESSIONS}/{first['id']}", headers=headers, json={"last_position": {"segment_index": 5}}
    )
    assert api.client.get(position_url(document_id), headers=headers).json() == {
        "last_position": {"segment_index": 5}
    }

    # 위치를 아직 기록하지 않은 새 세션은 이전 위치를 가리지 않는다.
    second = api.client.post(SESSIONS, headers=headers, json={"document_id": document_id}).json()
    assert api.client.get(position_url(document_id), headers=headers).json() == {
        "last_position": {"segment_index": 5}
    }
    # 위치를 null로 지워도 마찬가지다.
    api.client.patch(f"{SESSIONS}/{second['id']}", headers=headers, json={"last_position": None})
    assert api.client.get(position_url(document_id), headers=headers).json() == {
        "last_position": {"segment_index": 5}
    }

    api.client.patch(
        f"{SESSIONS}/{second['id']}", headers=headers, json={"last_position": {"segment_index": 9}}
    )
    assert api.client.get(position_url(document_id), headers=headers).json() == {
        "last_position": {"segment_index": 9}
    }
    # 다른 문서의 위치와 섞이지 않는다.
    assert api.client.get(position_url(other_document_id), headers=headers).json() == {
        "last_position": None
    }


def test_other_users_session_is_404_and_untouched(
    api: Api, alice: uuid.UUID, bob: uuid.UUID
) -> None:
    document_id = create_document(api, alice)
    created = api.client.post(
        SESSIONS,
        headers=user_headers(alice),
        json={"document_id": document_id, "last_position": {"segment_index": 2}},
    ).json()

    response = api.client.patch(
        f"{SESSIONS}/{created['id']}",
        headers=user_headers(bob),
        json={"last_position": {"segment_index": 99}},
    )
    assert response.status_code == 404
    assert response.json() == {"detail": "독서 세션을 찾을 수 없다"}

    # bob의 위치 조회·세션 생성도 alice 문서에는 404(test_documents에서도 확인).
    assert api.client.get(position_url(document_id), headers=user_headers(bob)).status_code == 404
    assert api.client.get(position_url(document_id), headers=user_headers(alice)).json() == {
        "last_position": {"segment_index": 2}
    }


def test_unknown_session_is_404(api: Api, alice: uuid.UUID) -> None:
    response = api.client.patch(
        f"{SESSIONS}/{uuid.uuid4()}", headers=user_headers(alice), json={"last_position": {}}
    )
    assert response.status_code == 404


def test_reading_session_endpoints_require_auth(api: Api) -> None:
    assert api.client.post(SESSIONS, json={"document_id": str(uuid.uuid4())}).status_code == 401
    assert api.client.patch(f"{SESSIONS}/{uuid.uuid4()}", json={}).status_code == 401


def test_recent_documents_are_ordered_by_latest_session(api: Api, alice: uuid.UUID) -> None:
    headers = user_headers(alice)
    first, second, unread = (create_document(api, alice) for _ in range(3))
    for document_id in (first, second, first):
        api.client.post(SESSIONS, headers=headers, json={"document_id": document_id})

    response = api.client.get("/api/v1/documents/recent", headers=headers)
    assert response.status_code == 200
    # 같은 문서의 세션이 여러 개여도 한 번만 나오고, 읽은 적 없는 문서는 빠진다.
    assert [d["id"] for d in response.json()] == [first, second]
    assert unread not in [d["id"] for d in response.json()]

    response = api.client.get("/api/v1/documents/recent?limit=1", headers=headers)
    assert [d["id"] for d in response.json()] == [first]


def test_recent_documents_hide_other_users_reading(
    api: Api, alice: uuid.UUID, bob: uuid.UUID
) -> None:
    document_id = create_document(api, alice)
    api.client.post(SESSIONS, headers=user_headers(alice), json={"document_id": document_id})

    response = api.client.get("/api/v1/documents/recent", headers=user_headers(bob))
    assert response.status_code == 200
    assert response.json() == []


def test_recent_documents_reject_invalid_limit(api: Api, alice: uuid.UUID) -> None:
    for limit in (0, 21):
        response = api.client.get(
            f"/api/v1/documents/recent?limit={limit}", headers=user_headers(alice)
        )
        assert response.status_code == 422
