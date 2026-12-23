"""독서 세션과 마지막 독서 위치. 본인 문서·본인 세션만 다룬다."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.errors import FieldValueError, NotFoundError
from app.models import Document, ReadingSession
from app.services.documents import get_owned_document


def create_reading_session(
    session: Session,
    user_id: uuid.UUID,
    document_id: uuid.UUID,
    last_position: dict[str, Any] | None,
) -> ReadingSession:
    get_owned_document(session, user_id, document_id)
    reading_session = ReadingSession(
        user_id=user_id, document_id=document_id, last_position=last_position
    )
    session.add(reading_session)
    session.commit()
    return reading_session


def update_reading_session(
    session: Session, user_id: uuid.UUID, session_id: uuid.UUID, changes: dict[str, Any]
) -> ReadingSession:
    """changes의 키(last_position, ended_at)만 바꾼다."""
    reading_session = session.scalar(
        select(ReadingSession).where(
            ReadingSession.id == session_id, ReadingSession.user_id == user_id
        )
    )
    if reading_session is None:
        raise NotFoundError("독서 세션을 찾을 수 없다")
    ended_at: datetime | None = changes.get("ended_at")
    if ended_at is not None and ended_at < reading_session.started_at:
        # DB CHECK(ck_reading_sessions_period)에 막히기 전에 422로 알린다.
        raise FieldValueError("ended_at", "ended_at은 started_at보다 앞설 수 없다", ended_at)
    for field, value in changes.items():
        setattr(reading_session, field, value)
    session.commit()
    return reading_session


def get_last_position(
    session: Session, user_id: uuid.UUID, document_id: uuid.UUID
) -> dict[str, Any] | None:
    """위치가 기록된 세션 중 가장 최근에 시작한 세션의 last_position. 없으면 None."""
    get_owned_document(session, user_id, document_id)
    return session.scalar(
        select(ReadingSession.last_position)
        .where(
            ReadingSession.user_id == user_id,
            ReadingSession.document_id == document_id,
            # JSONB 열에 Python None을 쓰면 SQL NULL이 아니라 JSON null이 저장되므로 둘 다 거른다.
            func.jsonb_typeof(ReadingSession.last_position) == "object",
        )
        .order_by(ReadingSession.started_at.desc(), ReadingSession.id.desc())
        .limit(1)
    )


def list_recent_documents(session: Session, user_id: uuid.UUID, limit: int) -> list[Document]:
    """독서 세션이 있는 본인 문서를 가장 최근에 읽기 시작한 순으로 돌려준다."""
    return list(
        session.scalars(
            select(Document)
            .join(ReadingSession, ReadingSession.document_id == Document.id)
            .where(Document.user_id == user_id, ReadingSession.user_id == user_id)
            .group_by(Document.id)
            .order_by(func.max(ReadingSession.started_at).desc(), Document.id.desc())
            .limit(limit)
        )
    )
