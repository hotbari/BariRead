import uuid
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db import get_session
from app.models import User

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


def get_token_user(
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


def get_current_user(
    token_user: Annotated[CurrentUser, Depends(get_token_user)],
    session: Annotated[Session, Depends(get_session)],
) -> CurrentUser:
    """토큰 사용자를 돌려주고, public.users에 행이 없으면 만든다(첫 인증 요청에서의 지연 생성).

    이미 있으면 아무것도 바꾸지 않으므로 반복 요청에도 중복이나 에러가 없다. DB 트리거 대신 여기서
    만드는 것은 Supabase가 아닌 Postgres에서도 같은 코드로 돌게 하기 위해서다.
    """
    statement = (
        insert(User)
        # users.email은 NOT NULL이다. 이메일이 없는 토큰(전화번호 로그인 등)은 빈 문자열로 둔다.
        .values(id=token_user.id, email=token_user.email or "")
        .on_conflict_do_nothing(index_elements=[User.id])
    )
    try:
        session.execute(statement)
        session.commit()
    except IntegrityError as exc:
        # Supabase에서는 users.id가 auth.users를 참조한다. 계정이 지워진 뒤 아직 만료되지 않은
        # 토큰이면 FK 위반이 나므로 인증 실패로 돌려준다.
        session.rollback()
        raise _unauthorized("User not found") from exc
    return token_user
