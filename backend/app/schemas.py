"""API 요청·응답 모델. backend/openapi.json 스냅샷의 스키마가 이 정의에서 나온다."""

import uuid
from datetime import date, datetime
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit, urlunsplit

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from app.extraction import FailureCode

NUL_MESSAGE = "NUL 문자(\\u0000)는 쓸 수 없다"


def reject_nul(value: str) -> str:
    # Postgres text·jsonb는 NUL 문자를 저장하지 못한다(저장 시 500 대신 422로 막는다).
    if "\x00" in value:
        raise ValueError(NUL_MESSAGE)
    return value


def reject_nul_in_json(value: Any) -> Any:
    """JSON 값 안의 모든 문자열(객체 키 포함)에서 NUL 문자를 거부한다."""
    if isinstance(value, str):
        reject_nul(value)
    elif isinstance(value, dict):
        for key, item in value.items():
            reject_nul(key)
            reject_nul_in_json(item)
    elif isinstance(value, list):
        for item in value:
            reject_nul_in_json(item)
    return value


Title = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=500),
    AfterValidator(reject_nul),
]
Author = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=500),
    AfterValidator(reject_nul),
]

DEFAULT_PORTS = {"http": 80, "https": 443}
# 정규화한 URL의 최대 바이트 수. (user_id, source_url) UNIQUE 인덱스 항목 크기 제한 안에 둔다.
MAX_URL_BYTES = 2048


def normalize_url(raw: str) -> str:
    """같은 문서를 가리키는 URL 표기를 하나로 맞춘다(중복 감지용).

    스킴·호스트를 소문자로, 기본 포트(80, 443)와 fragment(#...)를 빼고, 빈 경로는 `/`로 둔다.
    경로와 쿼리는 그대로 둔다. http·https가 아니거나 호스트가 없으면 ValueError.
    """
    reject_nul(raw)
    parts = urlsplit(raw.strip())
    scheme = parts.scheme.lower()
    if scheme not in DEFAULT_PORTS:
        raise ValueError("http 또는 https URL만 등록할 수 있다")
    host = parts.hostname
    if not host:
        raise ValueError("URL에 호스트가 없다")
    if parts.username is not None or parts.password is not None:
        raise ValueError("계정 정보(user:password@)가 들어 있는 URL은 등록할 수 없다")
    port = parts.port  # 숫자가 아니거나 범위를 벗어나면 ValueError
    netloc = f"[{host}]" if ":" in host else host
    if port is not None and port != DEFAULT_PORTS[scheme]:
        netloc = f"{netloc}:{port}"
    url = urlunsplit((scheme, netloc, parts.path or "/", parts.query, ""))
    if len(url.encode()) > MAX_URL_BYTES:
        raise ValueError(f"URL은 {MAX_URL_BYTES}바이트를 넘을 수 없다")
    return url


class DocumentUrlCreate(BaseModel):
    """웹 문서 등록(application/json). URL은 저장만 하고 이 요청에서 가져오지 않는다."""

    url: Annotated[str, Field(examples=["https://example.com/article"])]
    title: Title | None = None
    author: Author | None = None

    @field_validator("url")
    @classmethod
    def normalize(cls, value: str) -> str:
        return normalize_url(value)


class DocumentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    author: str | None
    source_url: str | None = Field(description="웹 문서의 정규화된 URL. PDF는 null")
    document_type: Literal["PDF", "WEB"]
    source_language: str | None
    status: Literal["UPLOADED", "PROCESSING", "READY", "FAILED"]
    created_at: datetime
    failure_code: FailureCode | None = Field(
        description="FAILED일 때 실패 사유 코드. 그 밖의 상태에서는 null"
    )
    failure_message: str | None = Field(
        description="FAILED일 때 사용자에게 보여 줄 실패 사유. 그 밖의 상태에서는 null"
    )
    published_date: date | None = Field(
        description="웹 아티클에서 추출한 발행일. 없거나 PDF면 null"
    )


class DocumentUpdate(BaseModel):
    """보낸 필드만 바꾼다. title은 null로 지울 수 없고, author는 null로 지울 수 있다."""

    title: Title | None = None
    author: Author | None = None

    @model_validator(mode="after")
    def title_not_null(self) -> "DocumentUpdate":
        if "title" in self.model_fields_set and self.title is None:
            raise ValueError("title은 null일 수 없다")
        return self


class DuplicateDocument(BaseModel):
    """409 응답. 같은 사용자가 이미 등록한 문서의 id를 알려 준다."""

    detail: str
    document_id: uuid.UUID


class SegmentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    segment_index: int
    page_number: int | None
    original_text: str
    translation: str | None
    start_offset: int | None
    end_offset: int | None


class SegmentPage(BaseModel):
    items: list[SegmentRead]
    total: int = Field(description="문서의 전체 세그먼트 수")


LastPosition = Annotated[
    dict[str, Any],
    Field(description='클라이언트가 정하는 독서 위치(JSON 객체). 예: {"segment_index": 12}'),
    AfterValidator(reject_nul_in_json),
]


class ReadingSessionCreate(BaseModel):
    document_id: uuid.UUID
    last_position: LastPosition | None = None


class ReadingSessionUpdate(BaseModel):
    """보낸 필드만 바꾼다. ended_at은 시간대가 있는 시각이어야 하고 started_at보다 앞설 수 없다."""

    last_position: LastPosition | None = None
    ended_at: AwareDatetime | None = None


class ReadingSessionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    document_id: uuid.UUID
    started_at: datetime
    ended_at: datetime | None
    last_position: dict[str, Any] | None


class ReadingPosition(BaseModel):
    last_position: dict[str, Any] | None = Field(
        description="이 문서에서 가장 최근에 시작한 세션 중 위치가 기록된 세션의 last_position. "
        "없으면 null"
    )
