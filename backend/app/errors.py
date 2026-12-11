"""서비스 계층 예외와 HTTP 응답 변환. 서비스 함수는 HTTP를 모르고 이 예외만 던진다."""

import math
import uuid
from datetime import UTC, datetime

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse

from app.ai.errors import AIError
from app.schemas import AIDailyLimitDetail, AIErrorDetail, DuplicateDocument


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


class ConflictError(Exception):
    """리소스의 현재 상태 때문에 요청을 처리할 수 없다(409)."""

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


class AIDailyLimitError(Exception):
    """오늘(UTC)의 AI 호출 한도를 다 썼다. resets_at(다음 UTC 자정)에 초기화된다."""

    def __init__(self, resets_at: datetime) -> None:
        super().__init__(f"AI 일일 한도 초과, 초기화 {resets_at.isoformat()}")
        self.resets_at = resets_at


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

    @app.exception_handler(ConflictError)
    async def conflict(request: Request, exc: ConflictError) -> JSONResponse:
        return JSONResponse(status_code=409, content={"detail": exc.detail})

    @app.exception_handler(AIError)
    async def ai_error(request: Request, exc: AIError) -> JSONResponse:
        # 사용자에게는 종류별로 정해 둔 문장만 보낸다(공급자 원문 메시지를 내보내지 않는다).
        body = AIErrorDetail(detail=exc.detail, code=exc.code, retryable=exc.retryable)
        headers = {}
        # AI_UNAVAILABLE(공급자가 알려 줄 때)과 AI_BUSY가 Retry-After를 갖는다.
        if (retry_after := getattr(exc, "retry_after_seconds", None)) is not None:
            headers["Retry-After"] = str(retry_after)
        return JSONResponse(
            status_code=exc.status_code, content=jsonable_encoder(body), headers=headers
        )

    @app.exception_handler(AIDailyLimitError)
    async def ai_daily_limit(request: Request, exc: AIDailyLimitError) -> JSONResponse:
        body = AIDailyLimitDetail(
            detail="오늘의 AI 사용 한도를 다 썼다. 초기화 시각 이후 다시 시도해 달라",
            code="AI_DAILY_LIMIT",
            retryable=False,
            resets_at=exc.resets_at,
        )
        seconds = max(1, math.ceil((exc.resets_at - datetime.now(UTC)).total_seconds()))
        return JSONResponse(
            status_code=429,
            content=jsonable_encoder(body),
            headers={"Retry-After": str(seconds)},
        )
