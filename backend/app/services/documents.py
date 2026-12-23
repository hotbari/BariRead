"""문서 등록·조회·수정·삭제.

모든 함수는 인증된 사용자의 user_id로 직접 거른다(RLS에 기대지 않는다, backend/README.md).
등록 함수(register_pdf_document, register_url_document)는 status UPLOADED인 문서를 커밋하고
돌려준다. 본문 추출(처리)과 상태 전이는 app/services/processing.py가 맡는다.
"""

import hashlib
import uuid
from collections.abc import Iterator
from typing import Any

from sqlalchemy import ColumnElement, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.errors import DuplicateDocumentError, NotFoundError
from app.models import Document, DocumentSegment
from app.storage import Storage, StorageObjectNotFound, document_object_key

PDF_CONTENT_TYPE = "application/pdf"
DEFAULT_TITLE = "제목 없음"


def get_owned_document(session: Session, user_id: uuid.UUID, document_id: uuid.UUID) -> Document:
    document = session.scalar(
        select(Document).where(Document.id == document_id, Document.user_id == user_id)
    )
    if document is None:
        raise NotFoundError("문서를 찾을 수 없다")
    return document


def _raise_if_duplicate(
    session: Session, user_id: uuid.UUID, condition: ColumnElement[bool]
) -> None:
    existing = session.scalar(select(Document.id).where(Document.user_id == user_id, condition))
    if existing is not None:
        raise DuplicateDocumentError(existing)


def _flush_new_document(
    session: Session, document: Document, duplicate_condition: ColumnElement[bool]
) -> None:
    """새 문서를 INSERT한다.

    동시 요청이 먼저 같은 문서를 넣었으면 UNIQUE 인덱스 위반을 DuplicateDocumentError로 바꾼다.
    """
    session.add(document)
    try:
        session.flush()
    except IntegrityError:
        session.rollback()
        _raise_if_duplicate(session, document.user_id, duplicate_condition)
        raise


def register_pdf_document(
    session: Session,
    storage: Storage,
    *,
    user_id: uuid.UUID,
    data: bytes,
    title: str | None,
    title_is_default: bool,
    author: str | None,
) -> Document:
    """검증을 마친 PDF 바이트를 저장소와 documents에 등록한다.

    title_is_default는 title이 사용자가 정한 값이 아닌지(파일 이름 등)이며, True면 처리할 때 PDF
    메타데이터의 제목으로 바꿀 수 있다. 같은 사용자가 같은 파일(SHA-256)을 이미 등록했으면
    DuplicateDocumentError.
    """
    content_hash = hashlib.sha256(data).hexdigest()
    is_same_file = Document.content_hash == content_hash
    _raise_if_duplicate(session, user_id, is_same_file)

    document_id = uuid.uuid4()
    key = document_object_key(user_id, document_id)
    document = Document(
        id=document_id,
        user_id=user_id,
        title=title or DEFAULT_TITLE,
        title_is_default=title_is_default,
        author=author,
        author_is_default=author is None,
        document_type="PDF",
        file_path=key,
        content_hash=content_hash,
        status="UPLOADED",
    )
    _flush_new_document(session, document, is_same_file)
    # 행을 먼저 넣어 중복을 거른 뒤 파일을 쓰고 커밋한다. 파일 쓰기가 실패하면 행도 남기지 않고,
    # 커밋이 실패하면 쓴 파일을 지운다.
    try:
        storage.save(key, data, PDF_CONTENT_TYPE)
    except Exception:
        session.rollback()
        raise
    try:
        session.commit()
    except Exception:
        storage.delete(key)
        raise
    return document


def register_url_document(
    session: Session,
    *,
    user_id: uuid.UUID,
    url: str,
    title: str | None,
    author: str | None,
) -> Document:
    """정규화된 URL을 웹 문서로 등록한다. URL은 처리(app/services/processing.py)할 때 가져온다.

    같은 사용자가 같은 URL을 이미 등록했으면 DuplicateDocumentError.
    """
    is_same_url = Document.source_url == url
    _raise_if_duplicate(session, user_id, is_same_url)
    document = Document(
        user_id=user_id,
        title=title or url,
        title_is_default=title is None,
        author=author,
        author_is_default=author is None,
        source_url=url,
        document_type="WEB",
        status="UPLOADED",
    )
    _flush_new_document(session, document, is_same_url)
    session.commit()
    return document


def list_documents(session: Session, user_id: uuid.UUID) -> list[Document]:
    statement = (
        select(Document)
        .where(Document.user_id == user_id)
        .order_by(Document.created_at.desc(), Document.id.desc())
    )
    return list(session.scalars(statement))


def update_document(
    session: Session, user_id: uuid.UUID, document_id: uuid.UUID, changes: dict[str, Any]
) -> Document:
    """changes의 키(title, author)만 바꾼다. 바꾼 제목·작성자는 처리 결과로 덮어쓰지 않는다."""
    document = get_owned_document(session, user_id, document_id)
    for field, value in changes.items():
        setattr(document, field, value)
    if "title" in changes:
        document.title_is_default = False
    if "author" in changes:
        document.author_is_default = False
    session.commit()
    return document


def delete_document(
    session: Session, storage: Storage, user_id: uuid.UUID, document_id: uuid.UUID
) -> None:
    """문서 행(세그먼트·세션 등은 FK CASCADE)과 저장된 원본 파일을 지운다(PRD 9.2).

    파일 삭제가 실패하면 행도 지우지 않아, 다시 요청해 지울 수 있게 한다.
    """
    document = get_owned_document(session, user_id, document_id)
    session.delete(document)
    session.flush()
    if document.file_path is not None:
        try:
            storage.delete(document.file_path)
        except Exception:
            session.rollback()
            raise
    session.commit()


def list_segments(
    session: Session, user_id: uuid.UUID, document_id: uuid.UUID, *, limit: int, offset: int
) -> tuple[list[DocumentSegment], int]:
    # 소유 확인과 전체 개수를 본문 조회 한 번에 함께 한다(원격 DB에서 쿼리마다 왕복이 든다).
    rows = session.execute(
        select(DocumentSegment, func.count().over())
        .join(Document, Document.id == DocumentSegment.document_id)
        .where(DocumentSegment.document_id == document_id, Document.user_id == user_id)
        .order_by(DocumentSegment.segment_index)
        .limit(limit)
        .offset(offset)
    ).all()
    if rows:
        return [segment for segment, _ in rows], rows[0][1]
    # 빈 페이지: 문서가 없거나 남의 것(404)인지, 범위 밖이거나 세그먼트가 없는지 가린다.
    get_owned_document(session, user_id, document_id)
    total = session.scalar(
        select(func.count())
        .select_from(DocumentSegment)
        .where(DocumentSegment.document_id == document_id)
    )
    return [], total or 0


def open_document_file(
    session: Session, storage: Storage, user_id: uuid.UUID, document_id: uuid.UUID
) -> Iterator[bytes]:
    """본인 PDF 문서의 원본 파일을 조각으로 읽는다. 웹 문서에는 원본 파일이 없다."""
    document = get_owned_document(session, user_id, document_id)
    if document.file_path is None:
        raise NotFoundError("원본 파일이 없는 문서다")
    try:
        return storage.open(document.file_path)
    except StorageObjectNotFound as exc:
        raise NotFoundError("원본 파일을 찾을 수 없다") from exc
