"""서비스 계층 예외와 HTTP 응답 변환. 서비스 함수는 HTTP를 모르고 이 예외만 던진다."""

import uuid

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse

from app.schemas import DuplicateDocument


class NotFoundError(Exception):
    """없거나 다른 사용자의 리소스. 존재 여부를 드러내지 않도록 둘 다 404로 돌려준다."""

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


class DuplicateDocumentError(Exception):
    """같은 사용자가 같은 파일(SHA-256)이나 같은 URL을 이미 등록했다."""

    def __init__(self, document_id: uuid.UUID) -> None:
        super().__init__(f"이미 등록된 문서: {document_id}")
        self.document_id = document_id


class FieldValueError(Exception):
    """요청 스키마는 맞지만 저장된 값과 비교해 받아들일 수 없는 필드 값(422)."""

    def __init__(self, field: str, message: str, value: object) -> None:
        super().__init__(message)
        self.field = field
        self.message = message
        self.value = value


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(NotFoundError)
    async def not_found(request: Request, exc: NotFoundError) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": exc.detail})

    @app.exception_handler(DuplicateDocumentError)
    async def duplicate(request: Request, exc: DuplicateDocumentError) -> JSONResponse:
        body = DuplicateDocument(detail="이미 등록한 문서다", document_id=exc.document_id)
        return JSONResponse(status_code=409, content=jsonable_encoder(body))

    @app.exception_handler(FieldValueError)
    async def field_value(request: Request, exc: FieldValueError) -> JSONResponse:
        # FastAPI 요청 검증 실패(422)와 같은 모양으로 돌려준다.
        error = {
            "type": "value_error",
            "loc": ["body", exc.field],
            "msg": exc.message,
            "input": exc.value,
        }
        return JSONResponse(status_code=422, content=jsonable_encoder({"detail": [error]}))
