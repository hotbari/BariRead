from collections.abc import Iterator

from fastapi import Request
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session


def create_db_engine(database_url: str) -> Engine:
    # create_engine은 접속하지 않는다. 첫 쿼리에서 연결한다.
    return create_engine(database_url, pool_pre_ping=True)


def get_session(request: Request) -> Iterator[Session]:
    """요청마다 Session 하나. 엔진은 create_app이 앱 상태에 만들어 둔다."""
    with Session(request.app.state.engine) as session:
        yield session
