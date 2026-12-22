import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated, Any

import anyio
from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    HTTPException,
    Query,
    Request,
    Response,
    status,
)
from fastapi.exceptions import RequestValidationError
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ValidationError
from sqlalchemy.orm import Session
from starlette.datastructures import UploadFile
from starlette.types import Message

from app.api.common import NOT_FOUND, ErrorDetail, get_storage
from app.auth import CurrentUser, get_current_user
from app.config import Settings, get_settings
from app.db import get_session
from app.schemas import (
    Author,
    DocumentRead,
    DocumentUpdate,
    DocumentUrlCreate,
    DuplicateDocument,
    ReadingPosition,
    SegmentPage,
    SegmentRead,
    Title,
)
from app.services import documents as service
from app.services import processing
from app.services.reading_sessions import get_last_position, list_recent_documents
from app.storage import Storage

router = APIRouter(prefix="/documents", tags=["documents"])

PDF_SIGNATURE = b"%PDF-"
UPLOAD_CHUNK_SIZE = 1024 * 1024
# multipart 본문에서 파일 말고 들어가는 것(경계 문자열, 파트 헤더, title·author)에 허용하는
# 바이트 수. 요청 본문 전체는 MAX_UPLOAD_BYTES + 이 값까지만 받는다.
MULTIPART_OVERHEAD_BYTES = 64 * 1024


@dataclass
class PdfUpload:
    data: bytes
    filename: str | None
    title: str | None
    author: str | None


class PdfUploadFields(BaseModel):
    title: Title | None = None
    author: Author | None = None


def _validation_error(exc: ValidationError) -> RequestValidationError:
    errors = exc.errors(include_url=False)
    return RequestValidationError([{**e, "loc": ("body", *e["loc"])} for e in errors])


def _too_large(max_bytes: int) -> HTTPException:
    return HTTPException(
        status.HTTP_413_CONTENT_TOO_LARGE, f"파일이 너무 크다(최대 {max_bytes}바이트)"
    )


def _limit_body(request: Request, max_bytes: int) -> Request:
    """요청 본문을 max_bytes + MULTIPART_OVERHEAD_BYTES까지만 받는 Request.

    Content-Length가 그보다 크면 본문을 읽기 전에, Content-Length가 없거나(chunked) 거짓이면
    받은 바이트가 그보다 커지는 순간 413으로 멈춘다. multipart 파서가 디스크·메모리에 쌓는 양도
    그만큼이다.
    """
    max_body = max_bytes + MULTIPART_OVERHEAD_BYTES
    content_length = request.headers.get("content-length", "")
    if content_length.isdigit() and int(content_length) > max_body:
        raise _too_large(max_bytes)
    receive = request.receive
    received = 0

    async def limited_receive() -> Message:
        nonlocal received
        message = await receive()
        if message["type"] == "http.request":
            received += len(message.get("body", b""))
            if received > max_body:
                raise _too_large(max_bytes)
        return message

    return Request(request.scope, limited_receive)


async def _read_limited(file: UploadFile, max_bytes: int) -> bytes:
    data = bytearray()
    while chunk := await file.read(UPLOAD_CHUNK_SIZE):
        data += chunk
        if len(data) > max_bytes:
            raise _too_large(max_bytes)
    return bytes(data)


async def _read_pdf_upload(request: Request, max_bytes: int) -> PdfUpload:
    request = _limit_body(request, max_bytes)
    async with request.form(max_files=1, max_fields=10) as form:
        file = form.get("file")
        if not isinstance(file, UploadFile):
            raise RequestValidationError(
                [{"type": "missing", "loc": ("body", "file"), "msg": "Field required"}]
            )
        # 폼에서 빈 칸으로 보낸 제목·작성자는 보내지 않은 것으로 본다.
        fields = {
            name: value
            for name in ("title", "author")
            if isinstance(value := form.get(name), str) and value.strip()
        }
        try:
            parsed = PdfUploadFields.model_validate(fields)
        except ValidationError as exc:
            raise _validation_error(exc) from exc
        data = await _read_limited(file, max_bytes)
        filename = file.filename
    # 확장자나 Content-Type이 아니라 파일 내용의 PDF 시그니처로 판단한다.
    if not data.startswith(PDF_SIGNATURE):
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "PDF 파일이 아니다")
    return PdfUpload(data=data, filename=filename, title=parsed.title, author=parsed.author)


async def read_document_input(
    request: Request, settings: Annotated[Settings, Depends(get_settings)]
) -> PdfUpload | DocumentUrlCreate:
    """요청 Content-Type으로 PDF 업로드(multipart)와 URL 등록(JSON)을 가른다."""
    media_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if media_type == "multipart/form-data":
        return await _read_pdf_upload(request, settings.max_upload_bytes)
    if media_type == "application/json":
        try:
            return DocumentUrlCreate.model_validate_json(await request.body())
        except ValidationError as exc:
            raise _validation_error(exc) from exc
    raise HTTPException(
        status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
        "multipart/form-data(PDF 업로드) 또는 application/json(URL 등록)만 받는다",
    )


async def _run_processing(
    limiter: anyio.CapacityLimiter, job: Callable[..., None], *args: Any
) -> None:
    # 처리 전용 한도(PROCESSING_CONCURRENCY)로 스레드에서 돌린다. 차례를 기다리는 동안에는 스레드도
    # DB 커넥션도 쥐지 않는다.
    await anyio.to_thread.run_sync(job, *args, limiter=limiter)


def _schedule_processing(
    request: Request, background_tasks: BackgroundTasks, job: Callable[..., None], *args: Any
) -> None:
    state = request.app.state
    background_tasks.add_task(
        _run_processing, state.processing_limiter, job, state.engine, state.storage, *args
    )


def _ensure_pending_capacity(
    session: Session, user_id: uuid.UUID, settings: Settings, exclude: uuid.UUID | None = None
) -> None:
    # 한 사용자가 처리 대기열을 독차지해 다른 사용자의 처리가 밀리지 않게 한다. count_pending이
    # 잡은 잠금은 이 요청이 문서를 넣거나 잡고 커밋할 때 풀린다.
    pending = processing.count_pending(session, user_id, exclude=exclude)
    if pending >= settings.processing_max_pending_per_user:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "처리를 기다리는 문서가 너무 많다. 앞선 문서의 처리가 끝난 뒤 다시 시도해 달라",
        )


def _default_pdf_title(filename: str | None) -> str | None:
    if not filename:
        return None
    # NUL 문자는 저장할 수 없으므로 뺀다.
    stem = filename.replace("\x00", "").rsplit("/", 1)[-1]
    if stem.lower().endswith(".pdf"):
        stem = stem[:-4]
    return stem.strip() or None


# 본문을 Request에서 직접 읽으므로 OpenAPI 요청 본문은 여기서 명시한다.
CREATE_REQUEST_BODY = {
    "required": True,
    "content": {
        "multipart/form-data": {
            "schema": {
                "type": "object",
                "required": ["file"],
                "properties": {
                    "file": {
                        "type": "string",
                        "format": "binary",
                        "description": "PDF 파일. %PDF- 시그니처로 검증하며 최대 크기는 "
                        "MAX_UPLOAD_BYTES(기본 50MB)",
                    },
                    "title": {
                        "type": "string",
                        "maxLength": 500,
                        "description": "비우면 파일 이름(.pdf 제외)",
                    },
                    "author": {"type": "string", "maxLength": 500},
                },
            }
        },
        "application/json": {"schema": DocumentUrlCreate.model_json_schema()},
    },
}


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    openapi_extra={"requestBody": CREATE_REQUEST_BODY},
    responses={
        409: {"model": DuplicateDocument, "description": "같은 파일 또는 같은 URL을 이미 등록함"},
        429: {"model": ErrorDetail, "description": "처리가 끝나지 않은 본인 문서가 너무 많음"},
        413: {"model": ErrorDetail, "description": "파일이 MAX_UPLOAD_BYTES보다 큼"},
        415: {"model": ErrorDetail, "description": "PDF가 아니거나 지원하지 않는 Content-Type"},
        422: {
            "description": "요청 값 검증 실패(http·https가 아닌 URL 등)",
            "content": {
                "application/json": {"schema": {"$ref": "#/components/schemas/HTTPValidationError"}}
            },
        },
    },
)
def create_document(
    request: Request,
    background_tasks: BackgroundTasks,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    payload: Annotated[PdfUpload | DocumentUrlCreate, Depends(read_document_input)],
    session: Annotated[Session, Depends(get_session)],
    storage: Annotated[Storage, Depends(get_storage)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> DocumentRead:
    """PDF 파일(multipart/form-data) 또는 웹 URL(application/json)로 문서를 등록한다.

    등록 직후 status는 UPLOADED이며, 응답을 보낸 뒤 백그라운드에서 본문 추출을 시작한다
    (PROCESSING → READY 또는 FAILED). 같은 사용자가 같은 파일(SHA-256)이나 같은 정규화 URL을 다시
    등록하면 409와 기존 문서 id를 돌려준다. 처리가 끝나지 않은(UPLOADED·PROCESSING) 본인 문서가
    PROCESSING_MAX_PENDING_PER_USER(기본 10)개 이상이면 429다.
    """
    _ensure_pending_capacity(session, user.id, settings)
    if isinstance(payload, PdfUpload):
        document = service.register_pdf_document(
            session,
            storage,
            user_id=user.id,
            data=payload.data,
            title=payload.title or _default_pdf_title(payload.filename),
            title_is_default=payload.title is None,
            author=payload.author,
        )
    else:
        document = service.register_url_document(
            session, user_id=user.id, url=payload.url, title=payload.title, author=payload.author
        )
    response = DocumentRead.model_validate(document)
    # 백그라운드 작업은 응답 뒤에도 이 요청의 의존성이 열린 채로 돈다. 요청 세션의 커넥션을 먼저
    # 풀에 돌려준다(처리가 오래 걸려도 커넥션을 쥐고 있지 않게).
    session.close()
    _schedule_processing(
        request, background_tasks, processing.process_document, settings, document.id
    )
    return response


@router.get("")
def list_documents(
    user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> list[DocumentRead]:
    """본인 문서 목록. 최신 등록순."""
    return [DocumentRead.model_validate(d) for d in service.list_documents(session, user.id)]


@router.get("/recent")
def list_recent(
    user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
    limit: Annotated[int, Query(ge=1, le=20)] = 5,
) -> list[DocumentRead]:
    """최근에 읽은 본인 문서. 가장 최근에 읽기 시작한 순."""
    return [DocumentRead.model_validate(d) for d in list_recent_documents(session, user.id, limit)]


@router.get("/{document_id}", responses=NOT_FOUND)
def get_document(
    document_id: uuid.UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> DocumentRead:
    return DocumentRead.model_validate(service.get_owned_document(session, user.id, document_id))


@router.patch("/{document_id}", responses=NOT_FOUND)
def update_document(
    document_id: uuid.UUID,
    body: DocumentUpdate,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> DocumentRead:
    """제목·작성자를 고친다. 보낸 필드만 바뀐다."""
    changes = body.model_dump(exclude_unset=True)
    document = service.update_document(session, user.id, document_id, changes)
    return DocumentRead.model_validate(document)


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT, responses=NOT_FOUND)
def delete_document(
    document_id: uuid.UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
    storage: Annotated[Storage, Depends(get_storage)],
) -> Response:
    """문서와 관련 데이터(세그먼트, 독서 세션 등), 저장된 원본 파일을 지운다."""
    service.delete_document(session, storage, user.id, document_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{document_id}/process",
    status_code=status.HTTP_202_ACCEPTED,
    responses={
        **NOT_FOUND,
        409: {"model": ErrorDetail, "description": "이미 처리 중(PROCESSING)인 문서"},
        429: {"model": ErrorDetail, "description": "처리가 끝나지 않은 본인 문서가 너무 많음"},
    },
)
def reprocess_document(
    document_id: uuid.UUID,
    request: Request,
    background_tasks: BackgroundTasks,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> DocumentRead:
    """문서를 다시 처리한다. 상태를 PROCESSING으로 바꿔 돌려주고 백그라운드에서 추출한다.

    처리가 성공하면 기존 세그먼트·본문을 새 결과로 바꾸고(READY), 실패하면(FAILED) 기존 결과를
    그대로 둔다.
    이미 PROCESSING이면 409다. 단 PROCESSING이 된 지 PROCESSING_STALE_SECONDS(기본 900초)가
    지났으면 멈춘 처리(서버 재시작 등)로 보고 다시 처리한다. 이 문서 말고도 처리가 끝나지 않은
    본인 문서가 PROCESSING_MAX_PENDING_PER_USER개 이상이면 429다.
    """
    service.get_owned_document(session, user.id, document_id)  # 없거나 남의 문서면 404
    _ensure_pending_capacity(session, user.id, settings, exclude=document_id)
    claim = processing.claim_document(
        session,
        document_id,
        stale_after_seconds=settings.processing_stale_seconds,
        user_id=user.id,
    )
    if claim is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "이미 처리 중인 문서다")
    document = service.get_owned_document(session, user.id, document_id)
    response = DocumentRead.model_validate(document)
    session.close()  # create_document와 같은 이유
    _schedule_processing(request, background_tasks, processing.run_claimed, settings, claim)
    return response


@router.get("/{document_id}/segments", responses=NOT_FOUND)
def list_segments(
    document_id: uuid.UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> SegmentPage:
    """문서 세그먼트를 segment_index 순으로 limit개씩 돌려준다."""
    items, total = service.list_segments(session, user.id, document_id, limit=limit, offset=offset)
    return SegmentPage(items=[SegmentRead.model_validate(s) for s in items], total=total)


@router.get(
    "/{document_id}/file",
    response_class=StreamingResponse,
    responses={
        200: {
            "content": {"application/pdf": {"schema": {"type": "string", "format": "binary"}}},
            "description": "PDF 원본",
        },
        **NOT_FOUND,
    },
)
def get_document_file(
    document_id: uuid.UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
    storage: Annotated[Storage, Depends(get_storage)],
) -> StreamingResponse:
    """PDF 문서의 원본 파일을 내려준다. 웹 문서는 원본 파일이 없어 404다."""
    chunks = service.open_document_file(session, storage, user.id, document_id)
    return StreamingResponse(
        chunks, media_type=service.PDF_CONTENT_TYPE, headers={"Content-Disposition": "inline"}
    )


@router.get("/{document_id}/reading-position", responses=NOT_FOUND)
def get_reading_position(
    document_id: uuid.UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> ReadingPosition:
    """이 문서의 마지막 독서 위치. 기록이 없으면 last_position이 null이다."""
    return ReadingPosition(last_position=get_last_position(session, user.id, document_id))
