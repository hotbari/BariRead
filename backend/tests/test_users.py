"""첫 인증 요청에서 public.users 행을 지연 생성한다(실제 Postgres)."""

import uuid
from collections.abc import Iterator

import psycopg
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.engine import URL

from app.config import Settings, get_settings
from app.main import create_app
from tests.conftest import Api
from tests.postgres import fresh_database, libpq_dsn, upgrade
from tests.tokens import SECRET, user_headers


def user_rows(dsn: str, user_id: uuid.UUID) -> list[tuple[uuid.UUID, str]]:
    with psycopg.connect(dsn) as conn:
        return conn.execute("SELECT id, email FROM users WHERE id = %s", (user_id,)).fetchall()


def test_first_request_creates_user_row(api: Api) -> None:
    user_id = uuid.uuid4()
    assert user_rows(api.dsn, user_id) == []

    response = api.client.get("/api/v1/me", headers=user_headers(user_id, "first@example.com"))
    assert response.status_code == 200
    assert response.json() == {"id": str(user_id), "email": "first@example.com"}
    assert user_rows(api.dsn, user_id) == [(user_id, "first@example.com")]


def test_repeated_requests_do_not_duplicate_user(api: Api) -> None:
    user_id = uuid.uuid4()
    headers = user_headers(user_id)
    for path in ("/api/v1/me", "/api/v1/me", "/api/v1/documents", "/api/v1/me"):
        assert api.client.get(path, headers=headers).status_code == 200
    assert len(user_rows(api.dsn, user_id)) == 1


def test_known_user_skips_the_users_write(api: Api) -> None:
    # 한 번 확인한 사용자는 이후 요청에서 users를 다시 쓰지 않는다(요청마다 DB 왕복을 줄이는 캐시).
    user_id = uuid.uuid4()
    headers = user_headers(user_id, "first@example.com")
    assert api.client.get("/api/v1/me", headers=headers).status_code == 200
    with psycopg.connect(api.dsn) as conn:
        conn.execute("DELETE FROM users WHERE id = %s", (user_id,))
    assert api.client.get("/api/v1/me", headers=headers).status_code == 200
    assert user_rows(api.dsn, user_id) == []


def test_existing_user_row_is_not_changed(api: Api) -> None:
    # ON CONFLICT DO NOTHING: 이미 있는 행은 토큰의 이메일이 달라도 그대로 둔다.
    user_id = uuid.uuid4()
    api.client.get("/api/v1/me", headers=user_headers(user_id, "old@example.com"))
    api.client.get("/api/v1/me", headers=user_headers(user_id, "new@example.com"))
    assert user_rows(api.dsn, user_id) == [(user_id, "old@example.com")]


def test_token_without_email_creates_row_with_empty_email(api: Api) -> None:
    user_id = uuid.uuid4()
    response = api.client.get("/api/v1/me", headers=user_headers(user_id, email=None))
    assert response.status_code == 200
    assert response.json()["email"] is None
    assert user_rows(api.dsn, user_id) == [(user_id, "")]


def test_rejected_token_creates_no_row(api: Api) -> None:
    user_id = uuid.uuid4()
    response = api.client.get("/api/v1/me", headers={"Authorization": "Bearer not-a-jwt"})
    assert response.status_code == 401
    assert user_rows(api.dsn, user_id) == []


@pytest.fixture
def supabase_like_client(pg_server: URL) -> Iterator[tuple[TestClient, str]]:
    # Supabase처럼 auth.users가 있어 users.id에 FK가 걸린 database
    with fresh_database(pg_server, auth_users=True) as db_url:
        upgrade(db_url)
        settings = Settings(
            _env_file=None,
            supabase_jwt_secret=SECRET,
            database_url=db_url.render_as_string(hide_password=False),
        )
        app = create_app(settings)
        app.dependency_overrides[get_settings] = lambda: settings
        try:
            with TestClient(app) as client:
                yield client, libpq_dsn(db_url)
        finally:
            app.state.engine.dispose()


def test_user_row_created_when_auth_user_exists(
    supabase_like_client: tuple[TestClient, str],
) -> None:
    client, dsn = supabase_like_client
    user_id = uuid.uuid4()
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute("INSERT INTO auth.users (id) VALUES (%s)", (user_id,))
    assert client.get("/api/v1/me", headers=user_headers(user_id)).status_code == 200
    assert client.get("/api/v1/me", headers=user_headers(user_id)).status_code == 200
    assert len(user_rows(dsn, user_id)) == 1


def test_deleted_auth_user_token_is_unauthorized(
    supabase_like_client: tuple[TestClient, str],
) -> None:
    # 계정이 지워진 뒤 아직 만료되지 않은 토큰: auth.users에 없으므로 FK 위반 대신 401
    client, dsn = supabase_like_client
    user_id = uuid.uuid4()
    response = client.get("/api/v1/me", headers=user_headers(user_id))
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert user_rows(dsn, user_id) == []
