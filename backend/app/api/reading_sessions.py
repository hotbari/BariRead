import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.common import NOT_FOUND
from app.auth import CurrentUser, get_current_user
from app.db import get_session
from app.schemas import ReadingSessionCreate, ReadingSessionRead, ReadingSessionUpdate
from app.services import reading_sessions as service

router = APIRouter(prefix="/reading-sessions", tags=["reading-sessions"])


@router.post("", status_code=status.HTTP_201_CREATED, responses=NOT_FOUND)
def create_reading_session(
    body: ReadingSessionCreate,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> ReadingSessionRead:
    """본인 문서에 독서 세션을 연다. started_at은 서버 시각이다."""
    reading_session = service.create_reading_session(
        session, user.id, body.document_id, body.last_position
    )
    return ReadingSessionRead.model_validate(reading_session)


@router.patch("/{session_id}", responses=NOT_FOUND)
def update_reading_session(
    session_id: uuid.UUID,
    body: ReadingSessionUpdate,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> ReadingSessionRead:
    """독서 위치(last_position)와 종료 시각(ended_at)을 갱신한다. 보낸 필드만 바뀐다."""
    changes = body.model_dump(exclude_unset=True)
    reading_session = service.update_reading_session(session, user.id, session_id, changes)
    return ReadingSessionRead.model_validate(reading_session)
