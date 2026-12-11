import time
import uuid

import jwt
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.config import Settings, get_settings
from app.main import create_app

SECRET = "test-jwt-secret-at-least-32-bytes-long!!"
USER_ID = str(uuid.uuid4())


@pytest.fixture
def client() -> TestClient:
    settings = Settings(
        _env_file=None,
        supabase_jwt_secret=SECRET,
        cors_origins="http://localhost:3000",
    )
    app = create_app(settings)
    app.dependency_overrides[get_settings] = lambda: settings
    return TestClient(app)


def make_token(
    *,
    secret: str = SECRET,
    algorithm: str = "HS256",
    exp_offset: int = 3600,
    **overrides: object,
) -> str:
    now = int(time.time())
    claims: dict[str, object] = {
        "sub": USER_ID,
        "email": "reader@example.com",
        "aud": "authenticated",
        "role": "authenticated",
        "iat": now,
        "exp": now + exp_offset,
    }
    claims.update(overrides)
    claims = {k: v for k, v in claims.items() if v is not None}
    return jwt.encode(claims, secret, algorithm=algorithm)


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_health_without_auth(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_me_returns_token_user(client: TestClient) -> None:
    response = client.get("/api/v1/me", headers=auth(make_token()))
    assert response.status_code == 200
    assert response.json() == {"id": USER_ID, "email": "reader@example.com"}


@pytest.mark.parametrize(
    "headers",
    [
        pytest.param({}, id="no-header"),
        pytest.param({"Authorization": "Bearer"}, id="empty-bearer"),
        pytest.param({"Authorization": "Basic dXNlcjpwYXNz"}, id="wrong-scheme"),
        pytest.param({"Authorization": "Bearer not-a-jwt"}, id="malformed"),
        pytest.param(auth(make_token(secret="another-secret-also-32-bytes-long!!!")), id="bad-sig"),
        pytest.param(auth(make_token(exp_offset=-60)), id="expired"),
        pytest.param(auth(make_token(aud="anon")), id="wrong-audience"),
        pytest.param(auth(make_token(aud=None)), id="no-audience"),
        pytest.param(auth(make_token(exp=None)), id="no-exp"),
        pytest.param(auth(make_token(sub=None)), id="no-sub"),
        pytest.param(auth(make_token(sub="")), id="empty-sub"),
        pytest.param(auth(make_token(sub="not-a-uuid")), id="non-uuid-sub"),
        pytest.param(auth(make_token(algorithm="HS512")), id="other-alg"),
        pytest.param(
            auth(jwt.encode({"sub": USER_ID, "aud": "authenticated"}, None, algorithm="none")),
            id="alg-none",
        ),
    ],
)
def test_me_rejects_missing_or_invalid_token(client: TestClient, headers: dict[str, str]) -> None:
    response = client.get("/api/v1/me", headers=headers)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_cors_allows_configured_origin(client: TestClient) -> None:
    response = client.options(
        "/api/v1/me",
        headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "GET"},
    )
    assert response.headers["access-control-allow-origin"] == "http://localhost:3000"

    response = client.options(
        "/api/v1/me",
        headers={"Origin": "http://evil.example", "Access-Control-Request-Method": "GET"},
    )
    assert "access-control-allow-origin" not in response.headers


def test_settings_reads_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SUPABASE_JWT_SECRET", SECRET)
    monkeypatch.setenv("CORS_ORIGINS", "http://a.test, http://b.test")
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@db.test:5432/x")
    settings = Settings(_env_file=None)
    assert settings.cors_origin_list == ["http://a.test", "http://b.test"]
    assert settings.database_url == "postgresql+psycopg://u:p@db.test:5432/x"


def test_settings_default_cors_origin(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CORS_ORIGINS", raising=False)
    settings = Settings(_env_file=None, supabase_jwt_secret=SECRET)
    assert settings.cors_origin_list == ["http://localhost:3000"]


@pytest.mark.parametrize("secret", ["", "too-short-secret"])
def test_settings_rejects_empty_or_short_jwt_secret(secret: str) -> None:
    # .env.example을 그대로 복사한 빈 값은 요청 시 500이 아니라 기동 시점에 실패해야 한다.
    with pytest.raises(ValidationError, match="supabase_jwt_secret"):
        Settings(_env_file=None, supabase_jwt_secret=secret)
