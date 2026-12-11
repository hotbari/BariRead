import uuid
from dataclasses import dataclass
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ValidationError
from sqlalchemy.orm import Session
from starlette.datastructures import UploadFile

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
from app.services.reading_sessions import get_last_position
from app.storage import Storage

router = APIRouter(prefix="/documents", tags=["documents"])

PDF_SIGNATURE = b"%PDF-"
UPLOAD_CHUNK_SIZE = 1024 * 1024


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


async def _read_limited(file: UploadFile, max_bytes: int) -> bytes:
    data = bytearray()
    while chunk := await file.read(UPLOAD_CHUNK_SIZE):
        data += chunk
        if len(data) > max_bytes:
            raise HTTPException(
                status.HTTP_413_CONTENT_TOO_LARGE,
                f"파일이 너무 크다(최대 {max_bytes}바이트)",
            )
    return bytes(data)


async def _read_pdf_upload(request: Request, max_bytes: int) -> PdfUpload:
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


def _default_pdf_title(filename: str | None) -> str | None:
    if not filename:
        return None
    stem = filename.rsplit("/", 1)[-1]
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
    user: Annotated[CurrentUser, Depends(get_current_user)],
    payload: Annotated[PdfUpload | DocumentUrlCreate, Depends(read_document_input)],
    session: Annotated[Session, Depends(get_session)],
    storage: Annotated[Storage, Depends(get_storage)],
) -> DocumentRead:
    """PDF 파일(multipart/form-data) 또는 웹 URL(application/json)로 문서를 등록한다.

    등록 직후 status는 UPLOADED다. 같은 사용자가 같은 파일(SHA-256)이나 같은 정규화 URL을 다시
    등록하면 409와 기존 문서 id를 돌려준다.
    """
    if isinstance(payload, PdfUpload):
        document = service.register_pdf_document(
            session,
            storage,
            user_id=user.id,
            data=payload.data,
            title=payload.title or _default_pdf_title(payload.filename),
            author=payload.author,
        )
    else:
        document = service.register_url_document(
            session, user_id=user.id, url=payload.url, title=payload.title, author=payload.author
        )
    return DocumentRead.model_validate(document)


@router.get("")
def list_documents(
    user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> list[DocumentRead]:
    """본인 문서 목록. 최신 등록순."""
    return [DocumentRead.model_validate(d) for d in service.list_documents(session, user.id)]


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
