from collections.abc import Iterator

from fastapi import Request
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session

# 이보다 오래된 연결은 쓰기 전에 닫고 새로 맺는다. 서버·중계의 유휴 연결 정리보다 먼저 버린다.
POOL_RECYCLE_SECONDS = 300


def create_db_engine(database_url: str) -> Engine:
    # create_engine은 접속하지 않는다. 첫 쿼리에서 연결한다.
    # 풀 밖의 연결은 쓰고 나면 닫혀, 요청이 몰릴 때마다 연결을 새로 맺는 비용(수 초)을 낸다.
    # Supabase 세션 풀러는 연결을 15개까지만 허용하므로 pool_size + max_overflow를 그 안에 둔다.
    # 요청마다 연결을 확인(pre_ping)하면 왕복이 하나 더 든다. 대신 오래된 연결은 다시 맺는다.
    return create_engine(
        database_url, pool_size=10, max_overflow=2, pool_recycle=POOL_RECYCLE_SECONDS
    )


def get_session(request: Request) -> Iterator[Session]:
    """요청마다 Session 하나. 엔진은 create_app이 앱 상태에 만들어 둔다.

    expire_on_commit=False: commit 뒤 응답을 만들 때 행을 다시 읽는 DB 왕복을 하지 않는다.
    서버 기본값(created_at 등)은 INSERT의 RETURNING으로 이미 채워진다.
    """
    with Session(request.app.state.engine, expire_on_commit=False) as session:
        yield session
