"""테스트용 Supabase access token(HS256)."""

import time
import uuid

import jwt

SECRET = "test-jwt-secret-at-least-32-bytes-long!!"
USER_ID = str(uuid.uuid4())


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


def user_headers(user_id: uuid.UUID, email: str | None = "reader@example.com") -> dict[str, str]:
    """user_id 사용자의 Authorization 헤더. email=None이면 email 클레임을 뺀다."""
    return auth(make_token(sub=str(user_id), email=email))
