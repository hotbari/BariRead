import uuid
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWK
from pydantic import BaseModel
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db import get_session
from app.jwks import ASYMMETRIC_ALGORITHMS, JwksCache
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


def _verification_key(
    token: str, settings: Settings, jwks: JwksCache | None
) -> tuple[str | PyJWK, str]:
    """토큰 헤더의 alg로 검증 경로를 고른다. 설정되지 않은 방식의 알고리즘은 거부한다.

    HS256은 SUPABASE_JWT_SECRET이 있을 때만, ES256·RS256은 SUPABASE_URL(JWKS)이 있을 때만 받는다.
    HS256 토큰은 공유 비밀로만, 비대칭 토큰은 JWKS 공개 키로만 검증하므로 공개 키를 HMAC 비밀로
    쓰는 알고리즘 혼동이 생기지 않는다.
    """
    header = jwt.get_unverified_header(token)
    alg = header.get("alg")
    secret = settings.supabase_jwt_secret.get_secret_value()
    if alg == "HS256" and secret:
        return secret, alg
    if alg in ASYMMETRIC_ALGORITHMS and jwks is not None:
        kid = header.get("kid")
        if not isinstance(kid, str):
            raise jwt.InvalidTokenError("kid가 없다")
        # 조회 실패나 모르는 kid면 None이다(원인은 jwks 모듈이 로그에 남긴다).
        key = jwks.get_key(kid)
        if key is None:
            raise jwt.InvalidTokenError("검증할 공개 키가 없다")
        # PyJWK로 넘기면 PyJWT가 토큰의 alg와 키의 알고리즘이 같은지도 확인한다.
        return key, alg
    raise jwt.InvalidAlgorithmError("허용하지 않는 알고리즘")


def get_token_user(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> CurrentUser:
    """Authorization: Bearer 헤더의 Supabase JWT(HS256 또는 JWKS의 ES256·RS256)를 검증하고
    사용자를 돌려준다."""
    if credentials is None:
        raise _unauthorized("Not authenticated")
    try:
        key, alg = _verification_key(credentials.credentials, settings, request.app.state.jwks)
        claims = jwt.decode(
            credentials.credentials,
            key,
            algorithms=[alg],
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
    request: Request,
    token_user: Annotated[CurrentUser, Depends(get_token_user)],
    session: Annotated[Session, Depends(get_session)],
) -> CurrentUser:
    """토큰 사용자를 돌려주고, public.users에 행이 없으면 만든다(첫 인증 요청에서의 지연 생성).

    확인한 사용자는 프로세스 메모리에 기억해 이후 요청에서는 DB를 거치지 않는다. 계정이 지워져도
    서버를 다시 시작하기 전까지는 이 기억이 남는다.

    이미 있으면 아무것도 바꾸지 않으므로 반복 요청에도 중복이나 에러가 없다. DB 트리거 대신 여기서
    만드는 것은 Supabase가 아닌 Postgres에서도 같은 코드로 돌게 하기 위해서다.
    """
    known_user_ids: set[uuid.UUID] = request.app.state.known_user_ids
    if token_user.id in known_user_ids:
        return token_user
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
    known_user_ids.add(token_user.id)
    return token_user
