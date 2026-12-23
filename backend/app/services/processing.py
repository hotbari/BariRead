"""문서 처리(본문 추출)와 상태 전이: UPLOADED → PROCESSING → READY 또는 FAILED.

- 등록 API가 응답한 뒤 백그라운드(FastAPI BackgroundTasks)에서 process_document를 돌린다.
  재처리(POST /documents/{id}/process)는 요청 안에서 claim_document로 PROCESSING을 잡은 뒤
  run_claimed를 백그라운드로 돌린다.
- PROCESSING은 조건부 UPDATE 한 번으로 잡는다(claim). 이미 PROCESSING이면 잡지 못한다.
  단 processing_started_at이 PROCESSING_STALE_SECONDS보다 오래됐으면 서버 재시작 등으로 멈춘
  처리로 보고 다시 잡을 수 있다.
- 추출은 트랜잭션 밖에서 하고, 결과는 문서 행을 잠근 한 트랜잭션에서 기존 세그먼트·본문을 지우고
  새로 넣은 뒤 상태를 바꾼다. 그 사이 다른 처리가 같은 문서를 다시 잡았거나(processing_started_at이
  다르다) 문서가 지워졌으면 결과를 버린다. 세그먼트·본문은 마지막으로 성공한 처리의 결과이며,
  재처리가 실패해도 지우지 않는다(웹 페이지가 사라져도 이미 추출한 본문을 잃지 않게).
  세그먼트를 바꿀 때 문서의 전체 번역 작업 행도 지운다(이전 본문의 진행 상태라 새 본문과 맞지
  않는다).
- 원본 파일은 FAILED여도 지우지 않는다(PRD 2.2).
"""

import logging
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import Engine, Row, delete, func, or_, select, update
from sqlalchemy.orm import Session

from app.config import Settings
from app.extraction import ExtractedDocument, ExtractionError, segment_paragraphs
from app.extraction.fetch import SafeFetcher
from app.extraction.pdf import extract_pdf
from app.extraction.web import extract_web
from app.models import Document, DocumentContent, DocumentSegment, FullTranslationJob, User
from app.storage import Storage, StorageObjectNotFound

logger = logging.getLogger(__name__)

INTERNAL_ERROR_MESSAGE = "문서를 처리하는 중 서버 오류가 났다. 잠시 뒤 다시 처리해 달라"
# 처리가 끝나지 않은 상태. 사용자별 미완료 문서 수 상한(PROCESSING_MAX_PENDING_PER_USER)에 센다.
PENDING_STATUSES = ("UPLOADED", "PROCESSING")


@dataclass(frozen=True)
class Claim:
    document_id: uuid.UUID
    started_at: datetime


def claim_document(
    session: Session,
    document_id: uuid.UUID,
    *,
    stale_after_seconds: int,
    user_id: uuid.UUID | None = None,
    only_uploaded: bool = False,
) -> Claim | None:
    """문서를 PROCESSING으로 잡고 커밋한다. 처리 중(오래되지 않은 PROCESSING)이거나 없으면 None.

    user_id를 주면 그 사용자의 문서만 잡는다. only_uploaded=True면 아직 처리하지 않은(UPLOADED)
    문서만 잡는다.
    """
    stale_before = func.now() - timedelta(seconds=stale_after_seconds)
    claimable = (
        Document.status == "UPLOADED"
        if only_uploaded
        else or_(
            Document.status != "PROCESSING",
            Document.processing_started_at.is_(None),
            Document.processing_started_at < stale_before,
        )
    )
    statement = (
        update(Document)
        .where(Document.id == document_id, claimable)
        .values(
            status="PROCESSING",
            processing_started_at=func.clock_timestamp(),
            failure_code=None,
            failure_message=None,
        )
        .returning(Document.processing_started_at)
    )
    if user_id is not None:
        statement = statement.where(Document.user_id == user_id)
    started_at = session.scalar(statement)
    session.commit()
    if started_at is None:
        return None
    return Claim(document_id=document_id, started_at=started_at)


def count_pending(session: Session, user_id: uuid.UUID, *, exclude: uuid.UUID | None = None) -> int:
    """사용자의 미완료(UPLOADED·PROCESSING) 문서 수. exclude 문서는 세지 않는다.

    세기 전에 그 사용자의 users 행을 트랜잭션이 끝날 때까지 잠근다. 같은 사용자의 등록·재처리가
    동시에 와도 세고 넣는(커밋하는) 사이에 끼어들지 못해 상한을 넘지 않는다.
    """
    session.execute(select(User.id).where(User.id == user_id).with_for_update())
    statement = (
        select(func.count())
        .select_from(Document)
        .where(Document.user_id == user_id, Document.status.in_(PENDING_STATUSES))
    )
    if exclude is not None:
        statement = statement.where(Document.id != exclude)
    return session.scalar(statement) or 0


def _start(session: Session, claim: Claim) -> Claim | None:
    """처리를 실제로 시작하는 시각으로 processing_started_at을 다시 적는다.

    재처리는 요청에서 잡은 뒤 차례(PROCESSING_CONCURRENCY)를 기다리므로, 멈춘 처리를 가르는
    기준이 기다린 시간이 아니라 처리한 시간이 되게 한다. 그 사이 다른 처리가 잡았거나 문서가
    지워졌으면 None.
    """
    started_at = session.scalar(
        update(Document)
        .where(
            Document.id == claim.document_id,
            Document.status == "PROCESSING",
            Document.processing_started_at == claim.started_at,
        )
        .values(processing_started_at=func.clock_timestamp())
        .returning(Document.processing_started_at)
    )
    session.commit()
    if started_at is None:
        return None
    return Claim(document_id=claim.document_id, started_at=started_at)


def _extract(source: Row, storage: Storage, settings: Settings) -> ExtractedDocument:
    if source.document_type == "PDF":
        if source.file_path is None:
            raise ExtractionError("FILE_MISSING", "원본 파일이 없다")
        try:
            data = b"".join(storage.open(source.file_path))
        except StorageObjectNotFound as exc:
            raise ExtractionError("FILE_MISSING", "저장소에서 원본 파일을 찾을 수 없다") from exc
        return extract_pdf(data)
    fetcher = SafeFetcher(
        timeout=settings.fetch_timeout_seconds,
        max_bytes=settings.fetch_max_bytes,
        allow_private_hosts=settings.fetch_allow_private_hosts,
    )
    return extract_web(source.source_url, fetcher)


def _lock_claimed(session: Session, claim: Claim) -> Document | None:
    """문서 행을 잠그고, 아직 이 처리가 잡고 있을 때만 돌려준다."""
    document = session.scalar(
        select(Document).where(Document.id == claim.document_id).with_for_update()
    )
    if (
        document is None
        or document.status != "PROCESSING"
        or document.processing_started_at != claim.started_at
    ):
        return None
    return document


def _replace_content(session: Session, document_id: uuid.UUID) -> None:
    # 전체 번역은 NOT_STARTED로 돌아가고, 진행 중이던 실행은 자기 작업 행을 찾지 못해 끝난다.
    # 작업 행을 세그먼트보다 먼저 지운다. 전체 번역의 문단 저장이 작업 행 → 세그먼트 순서로 잠그므로
    # 같은 순서로 잠가야 서로를 기다리는 교착(DeadlockDetected)이 나지 않는다.
    session.execute(delete(FullTranslationJob).where(FullTranslationJob.document_id == document_id))
    session.execute(delete(DocumentSegment).where(DocumentSegment.document_id == document_id))
    session.execute(delete(DocumentContent).where(DocumentContent.document_id == document_id))


def _save_result(session: Session, claim: Claim, extracted: ExtractedDocument) -> None:
    document = _lock_claimed(session, claim)
    if document is None:
        logger.info("문서 %s의 처리 결과를 버린다(삭제되었거나 다시 처리 중)", claim.document_id)
        session.rollback()
        return
    segmented = segment_paragraphs(extracted.paragraphs)
    _replace_content(session, document.id)
    session.add(DocumentContent(document_id=document.id, content=segmented.content))
    session.add_all(
        DocumentSegment(
            document_id=document.id,
            segment_index=draft.segment_index,
            page_number=draft.page_number,
            original_text=draft.original_text,
            start_offset=draft.start_offset,
            end_offset=draft.end_offset,
            bold=draft.bold,
            italic=draft.italic,
        )
        for draft in segmented.segments
    )
    # 사용자가 정한 제목·작성자는 덮어쓰지 않는다.
    if extracted.title and document.title_is_default:
        document.title = extracted.title
    if extracted.author and document.author_is_default:
        document.author = extracted.author
    if extracted.published_date is not None:
        document.published_date = extracted.published_date
    document.status = "READY"
    session.commit()


def _save_failure(session: Session, claim: Claim, code: str, message: str) -> None:
    document = _lock_claimed(session, claim)
    if document is None:
        session.rollback()
        return
    document.status = "FAILED"
    document.failure_code = code
    document.failure_message = message
    session.commit()


def run_claimed(engine: Engine, storage: Storage, settings: Settings, claim: Claim) -> None:
    """잡아 둔 문서를 추출해 READY 또는 FAILED로 끝낸다. 예외를 밖으로 던지지 않는다."""
    with Session(engine) as session:
        try:
            started = _start(session, claim)
            if started is None:
                return
            claim = started
            source = session.execute(
                select(Document.document_type, Document.file_path, Document.source_url).where(
                    Document.id == claim.document_id
                )
            ).one_or_none()
            # 추출(네트워크·파일 읽기)하는 동안 트랜잭션을 열어 두지 않는다.
            session.rollback()
            if source is None:
                return
            try:
                extracted = _extract(source, storage, settings)
            except ExtractionError as exc:
                logger.info("문서 %s 처리 실패: %s", claim.document_id, exc)
                _save_failure(session, claim, exc.code, exc.message)
                return
            _save_result(session, claim, extracted)
        except Exception:
            logger.exception("문서 %s 처리 중 예외", claim.document_id)
            session.rollback()
            try:
                _save_failure(session, claim, "INTERNAL_ERROR", INTERNAL_ERROR_MESSAGE)
            except Exception:
                # DB에도 쓰지 못하면 PROCESSING으로 남고, PROCESSING_STALE_SECONDS 뒤
                # 재처리할 수 있다.
                logger.exception("문서 %s의 실패 상태를 저장하지 못했다", claim.document_id)


def process_document(
    engine: Engine, storage: Storage, settings: Settings, document_id: uuid.UUID
) -> None:
    """등록 직후 백그라운드 작업. 문서가 아직 UPLOADED면 잡아서 처리한다.

    그 사이 재처리 요청이 먼저 잡았거나 끝냈으면 아무것도 하지 않는다.
    """
    try:
        with Session(engine) as session:
            claim = claim_document(
                session,
                document_id,
                stale_after_seconds=settings.processing_stale_seconds,
                only_uploaded=True,
            )
    except Exception:
        # 잡지 못하면 UPLOADED로 남고, POST /documents/{id}/process로 처리할 수 있다.
        logger.exception("문서 %s를 처리 상태로 바꾸지 못했다", document_id)
        return
    if claim is not None:
        run_claimed(engine, storage, settings, claim)
