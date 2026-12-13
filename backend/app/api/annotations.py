import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.common import NOT_FOUND, ErrorDetail
from app.auth import CurrentUser, get_current_user
from app.config import Settings, get_settings
from app.db import get_session
from app.schemas import AnnotationCreate, AnnotationPage, AnnotationRead, AnnotationUpdate
from app.services import annotations as service
from app.services.ai import Selection

router = APIRouter(prefix="/annotations", tags=["annotations"])

TOO_LARGE: dict[int | str, dict[str, Any]] = {
    413: {"model": ErrorDetail, "description": "선택 원문이나 메모가 글자 수 상한보다 김"},
}


def _check_length(field: str, value: str | None, max_chars: int) -> None:
    if len(value or "") > max_chars:
        raise HTTPException(
            status.HTTP_413_CONTENT_TOO_LARGE, f"{field}이(가) 너무 길다(최대 {max_chars}자)"
        )


@router.post("", status_code=status.HTTP_201_CREATED, responses={**NOT_FOUND, **TOO_LARGE})
def create_annotation(
    body: AnnotationCreate,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AnnotationRead:
    """선택 위치에 하이라이트(색상)와 메모를 저장한다. AI를 부르지 않는다.

    선택 원문은 서버가 세그먼트 원문과 대조한다(다르면 422). 겹치는 주석도 따로 저장한다.
    """
    _check_length("selected_text", body.selected_text, settings.annotation_text_max_chars)
    _check_length("note", body.note, settings.annotation_note_max_chars)
    annotation = service.create_annotation(
        session,
        user.id,
        Selection(
            document_id=body.document_id,
            segment_id=body.segment_id,
            selected_text=body.selected_text,
            start_offset=body.start_offset,
            end_offset=body.end_offset,
            # 주석은 AI를 부르지 않으므로 목표 언어를 쓰지 않는다.
            target_language="",
        ),
        body.color,
        body.note,
    )
    return AnnotationRead.model_validate(annotation)


@router.get("", responses=NOT_FOUND)
def list_annotations(
    user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
    document_id: Annotated[
        uuid.UUID | None,
        Query(description="이 문서의 주석만(읽는 순서). 없거나 남의 문서면 404"),
    ] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> AnnotationPage:
    """본인 주석을 limit개씩 돌려준다.

    document_id가 있으면 그 문서의 주석을 세그먼트 순서·시작 위치 순으로(세그먼트가 사라진 주석은
    뒤), 없으면 본인 전체 주석을 최근 저장순으로.
    """
    items, total = service.list_annotations(
        session, user.id, document_id=document_id, limit=limit, offset=offset
    )
    return AnnotationPage(items=[AnnotationRead.model_validate(a) for a in items], total=total)


@router.get("/{annotation_id}", responses=NOT_FOUND)
def read_annotation(
    annotation_id: uuid.UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> AnnotationRead:
    return AnnotationRead.model_validate(service.get_annotation(session, user.id, annotation_id))


@router.patch("/{annotation_id}", responses={**NOT_FOUND, **TOO_LARGE})
def update_annotation(
    annotation_id: uuid.UUID,
    body: AnnotationUpdate,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AnnotationRead:
    """색상과 메모를 바꾼다. 보낸 필드만 바뀌며 메모에 따라 annotation_type을 다시 정한다."""
    _check_length("note", body.note, settings.annotation_note_max_chars)
    changes = body.model_dump(exclude_unset=True)
    annotation = service.update_annotation(session, user.id, annotation_id, changes)
    return AnnotationRead.model_validate(annotation)


@router.delete("/{annotation_id}", status_code=status.HTTP_204_NO_CONTENT, responses=NOT_FOUND)
def delete_annotation(
    annotation_id: uuid.UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> None:
    service.delete_annotation(session, user.id, annotation_id)
