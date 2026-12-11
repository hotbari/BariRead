import uuid
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel

from app.config import Settings, get_settings

# Supabase Auth가 발급하는 access token의 audience
SUPABASE_AUDIENCE = "authenticated"

# auto_error=False: 헤더가 없을 때 FastAPI 기본 응답 대신 아래에서 401을 직접 돌려준다.
bearer_scheme = HTTPBearer(auto_error=False)


class CurrentUser(BaseModel):
    id: uuid.UUID
    email: str | None = None


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> CurrentUser:
    """Authorization: Bearer 헤더의 Supabase JWT(HS256)를 검증하고 사용자를 돌려준다."""
    if credentials is None:
        raise _unauthorized("Not authenticated")
    try:
        claims = jwt.decode(
            credentials.credentials,
            settings.supabase_jwt_secret.get_secret_value(),
            algorithms=["HS256"],
            audience=SUPABASE_AUDIENCE,
            options={"require": ["exp", "sub", "aud"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise _unauthorized("Token expired") from exc
    except jwt.InvalidTokenError as exc:
        raise _unauthorized("Invalid token") from exc
    try:
        # Supabase의 sub는 auth.users.id(UUID)다. 이후 user_id 필터에 그대로 쓴다.
        user_id = uuid.UUID(claims["sub"])
    except ValueError as exc:
        raise _unauthorized("Invalid token") from exc
    return CurrentUser(id=user_id, email=claims.get("email"))
