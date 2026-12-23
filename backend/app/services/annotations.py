"""하이라이트·메모(PRD 5.2 annotations, Flow E). AI를 부르지 않는다.

저장 요청 하나의 순서:
1. 본인 문서의 세그먼트를 찾고(없거나 남의 것 404) 잠근다(FOR SHARE). 저장하는 사이에 문서 삭제나
   재처리가 세그먼트를 지우지 못한다.
2. 세그먼트 original_text[start_offset:end_offset](코드 포인트 기준)가 selected_text와 다르거나
   공백뿐이면 422. 길이 상한(413)은 API 계층이 먼저 본다.
3. 그대로 넣는다. 겹치거나 같은 위치의 주석도 병합하지 않고 따로 저장한다.

annotation_type은 서버가 정한다: 메모가 있으면 NOTE, 없으면 HIGHLIGHT(메모를 바꿀 때마다 다시
정한다).
annotations에는 user_id가 없으므로 모든 조회·수정은 문서(documents.user_id)를 거쳐 인증된 사용자로
직접 거른다(RLS에 기대지 않는다, backend/README.md). 문서를 지우면 주석은 FK(ON DELETE CASCADE)로
함께 지워지고, 재처리로 세그먼트가 바뀌면 segment_id가 null이 된다(선택 원문은 남는다).
"""

import uuid
from typing import Any

from sqlalchemy import ColumnElement, delete, func, select
from sqlalchemy.orm import Session

from app.errors import FieldValueError, NotFoundError
from app.models import Annotation, Document, DocumentSegment
from app.services.ai import Selection
from app.services.documents import get_owned_document


def _note_or_none(note: str | None) -> str | None:
    return note if note and note.strip() else None


def _type_of(note: str | None) -> str:
    return "NOTE" if note else "HIGHLIGHT"


def _owned(user_id: uuid.UUID) -> ColumnElement[bool]:
    """본인 문서의 주석만 남기는 조건."""
    return Annotation.document_id.in_(select(Document.id).where(Document.user_id == user_id))


def create_annotation(
    session: Session, user_id: uuid.UUID, selection: Selection, color: str, note: str | None
) -> Annotation:
    segment = session.scalar(
        select(DocumentSegment)
        .join(Document, Document.id == DocumentSegment.document_id)
        .where(
            DocumentSegment.id == selection.segment_id,
            DocumentSegment.document_id == selection.document_id,
            Document.user_id == user_id,
        )
        .with_for_update(read=True, of=DocumentSegment)
    )
    if segment is None:
        raise NotFoundError("문서 또는 세그먼트를 찾을 수 없다")
    start, end = selection.start_offset, selection.end_offset
    if end > len(segment.original_text) or segment.original_text[start:end] != (
        selection.selected_text
    ):
        raise FieldValueError(
            "selected_text",
            "선택 텍스트가 세그먼트의 start_offset~end_offset 위치 텍스트와 다르다",
            selection.selected_text,
        )
    if not selection.selected_text.strip():
        raise FieldValueError("selected_text", "공백만 선택할 수 없다", selection.selected_text)

    note = _note_or_none(note)
    annotation = Annotation(
        document_id=selection.document_id,
        segment_id=selection.segment_id,
        annotation_type=_type_of(note),
        selected_text=selection.selected_text,
        start_offset=start,
        end_offset=end,
        color=color,
        note=note,
    )
    session.add(annotation)
    session.commit()
    return annotation


def list_annotations(
    session: Session,
    user_id: uuid.UUID,
    *,
    document_id: uuid.UUID | None,
    limit: int,
    offset: int,
) -> tuple[list[Annotation], int]:
    """document_id가 있으면 그 문서의 주석을 읽는 순서로, 없으면 본인 전체를 최근 저장순으로."""
    conditions = [_owned(user_id)]
    if document_id is not None:
        conditions.append(Annotation.document_id == document_id)
    # 전체 개수를 본문 조회 한 번에 함께 한다(원격 DB에서 쿼리마다 왕복이 든다).
    query = select(Annotation, func.count().over()).where(*conditions)
    if document_id is not None:
        # 세그먼트가 사라진(재처리) 주석은 뒤에 둔다.
        query = query.outerjoin(DocumentSegment, DocumentSegment.id == Annotation.segment_id)
        order = [
            DocumentSegment.segment_index.asc().nulls_last(),
            Annotation.start_offset.asc().nulls_last(),
            Annotation.created_at,
            Annotation.id,
        ]
    else:
        order = [Annotation.created_at.desc(), Annotation.id]
    rows = session.execute(query.order_by(*order).limit(limit).offset(offset)).all()
    if rows:
        # 주석이 있으면 본인 문서임이 _owned 조건으로 확인된다.
        return [annotation for annotation, _ in rows], rows[0][1]
    # 빈 페이지: 문서가 없거나 남의 것(404)인지, 범위 밖이거나 주석이 없는지 가린다.
    if document_id is not None:
        get_owned_document(session, user_id, document_id)
    total = session.scalar(select(func.count()).select_from(Annotation).where(*conditions)) or 0
    return [], total


def get_annotation(session: Session, user_id: uuid.UUID, annotation_id: uuid.UUID) -> Annotation:
    annotation = session.scalar(
        select(Annotation).where(Annotation.id == annotation_id, _owned(user_id))
    )
    if annotation is None:
        raise NotFoundError("주석을 찾을 수 없다")
    return annotation


def update_annotation(
    session: Session, user_id: uuid.UUID, annotation_id: uuid.UUID, changes: dict[str, Any]
) -> Annotation:
    """changes의 키(color, note)만 바꾼다."""
    annotation = get_annotation(session, user_id, annotation_id)
    if "color" in changes:
        annotation.color = changes["color"]
    if "note" in changes:
        annotation.note = _note_or_none(changes["note"])
        annotation.annotation_type = _type_of(annotation.note)
    session.commit()
    return annotation


def delete_annotation(session: Session, user_id: uuid.UUID, annotation_id: uuid.UUID) -> None:
    deleted = session.scalar(
        delete(Annotation)
        .where(Annotation.id == annotation_id, _owned(user_id))
        .returning(Annotation.id)
    )
    if deleted is None:
        raise NotFoundError("주석을 찾을 수 없다")
    session.commit()
