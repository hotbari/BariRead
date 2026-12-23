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

from app.ai.context import AnalysisContext
from app.ai.prompts import SentenceAnalysis, TermNote, WordAnalysis
from app.ai.prompts.personalized import PersonalizedExample
from app.ai.prompts.word import ExampleSentence, RelatedWord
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
    bold: bool
    italic: bool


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


# BCP 47 언어 태그(ko, en, pt-BR 등). 프롬프트에 그대로 넣으므로 이 형식만 받는다.
TargetLanguage = Annotated[
    str, Field(pattern=r"^[a-z]{2,3}(-[A-Za-z0-9]{2,8})*$", max_length=16, examples=["ko"])
]


class SelectionRequest(BaseModel):
    """세그먼트 안의 선택 위치. 분석·번역·단어 저장 요청이 함께 쓴다."""

    document_id: uuid.UUID
    segment_id: uuid.UUID
    selected_text: Annotated[
        str,
        Field(
            min_length=1,
            description="세그먼트 original_text[start_offset:end_offset]와 같아야 한다",
        ),
        AfterValidator(reject_nul),
    ]
    start_offset: int = Field(
        ge=0,
        description="세그먼트 original_text 안의 선택 시작 위치. 유니코드 코드 포인트(Python "
        "문자열 인덱스) 기준이며 JavaScript 문자열 인덱스(UTF-16 코드 단위)와는 BMP 밖 글자(이모지 "
        "등)가 있으면 다르므로 클라이언트가 변환해 보낸다",
    )
    end_offset: int = Field(
        gt=0, description="선택 끝 위치(포함하지 않음). start_offset과 같은 코드 포인트 기준"
    )

    @model_validator(mode="after")
    def offsets_in_order(self) -> "SelectionRequest":
        if self.end_offset <= self.start_offset:
            raise ValueError("end_offset은 start_offset보다 커야 한다")
        return self


class AnalysisRequest(SelectionRequest):
    """선택 영역 분석 요청. 문맥은 서버가 이 세그먼트와 앞뒤 세그먼트에서 만든다."""

    target_language: TargetLanguage = "ko"


class AnalysisInfo(BaseModel):
    selected_text: str = Field(description="분석한 원문(앞뒤 공백 제거)")
    context: AnalysisContext
    ai_generated: bool = Field(
        default=True,
        description="항상 true. AI가 만든 설명이며 검증된 사전 정보가 아니다(PRD 12장 원칙 6)",
    )
    cached: bool = Field(description="같은 입력의 저장된 결과를 돌려줬으면 true(AI를 부르지 않음)")
    model: str = Field(description="결과를 만든 모델")


class WordAnalysisRead(AnalysisInfo, WordAnalysis):
    """단어 분석 결과(PRD 2.3 단어 선택)."""


class SentenceAnalysisRead(AnalysisInfo, SentenceAnalysis):
    """문장 분석 결과(PRD 2.3 문장 선택)."""


class AIUsageRead(BaseModel):
    """본인의 오늘(UTC) AI 사용량."""

    day: date = Field(description="UTC 날짜")
    request_count: int = Field(
        description="오늘 한도에 센 AI 호출 수. 캐시 적중은 빼고, 공급자가 응답하지 않은 실패는 "
        "하루 AI_DAILY_NO_RESPONSE_ALLOWANCE번을 넘는 만큼만 센다"
    )
    request_limit: int = Field(description="하루 AI 호출 한도(AI_DAILY_REQUEST_LIMIT)")
    remaining: int
    cache_hits: int = Field(description="캐시에서 돌려준 요청 수(한도에 세지 않는다)")
    input_tokens: int
    output_tokens: int
    resets_at: datetime = Field(description="한도가 초기화되는 시각(다음 UTC 자정)")


class AIErrorDetail(BaseModel):
    """AI 호출 오류. code로 종류를 가르고 retryable이 true면 잠시 뒤 다시 시도할 수 있다."""

    detail: str
    code: Literal[
        "AI_INVALID_RESPONSE",
        "AI_REFUSED",
        "AI_UNAVAILABLE",
        "AI_TIMEOUT",
        "AI_PROVIDER_ERROR",
        "AI_BUSY",
    ]
    retryable: bool


class AIDailyLimitDetail(BaseModel):
    """429. 오늘의 AI 호출 한도를 다 썼다. Retry-After 헤더(초)도 함께 보낸다."""

    detail: str
    code: Literal["AI_DAILY_LIMIT"]
    retryable: bool
    resets_at: datetime


class TranslationRequest(AnalysisRequest):
    """선택 영역 번역 요청. 문맥(선택 문장과 앞뒤 문장)은 서버가 세그먼트에서 만든다."""


class TranslationRead(BaseModel):
    """저장된 번역. 원문(source_text)과 번역문(translated_text)을 함께 담는다."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    document_id: uuid.UUID | None
    segment_id: uuid.UUID | None = Field(
        description="번역한 세그먼트. 문서를 재처리해 세그먼트가 바뀌면 null"
    )
    source_text: str = Field(description="번역한 원문(선택 텍스트, 앞뒤 공백 제거)")
    translated_text: str = Field(
        description="번역문. 전문 용어는 번역어 뒤 괄호에 원문 표기를 둔다"
    )
    source_language: str = Field(description="원문 언어(BCP 47). 감지하지 않으면 und")
    target_language: str
    terms: list[TermNote] = Field(description="전문 용어 설명. 없으면 빈 배열")
    context: AnalysisContext | None = Field(description="번역에 쓴 문맥(서버가 만든 앞뒤 문장)")
    model: str | None = Field(description="번역한 모델")
    ai_generated: bool = Field(
        default=True, description="항상 true. AI가 만든 번역이다(PRD 12장 원칙 6)"
    )
    created_at: datetime


class TranslationResult(TranslationRead):
    """선택 영역 번역 응답."""

    cached: bool = Field(description="같은 입력의 저장된 번역을 돌려줬으면 true(AI를 부르지 않음)")


class TranslationPage(BaseModel):
    items: list[TranslationRead]
    total: int = Field(description="필터에 맞는 본인 번역 수")


class FullTranslationRequest(BaseModel):
    """전체 번역 요청. 기본은 아직 번역하지 않은(PENDING) 문단을 모두 번역한다.

    retry_failed와 segment_ids는 함께 쓸 수 없다. 이미 번역된(DONE) 문단은 어떤 경우에도 다시
    번역하지 않는다.
    """

    document_id: uuid.UUID
    target_language: TargetLanguage = Field(
        default="ko",
        description="목표 언어. 이전 요청과 다르면 이전 번역을 모두 지우고 처음부터 번역한다",
    )
    retry_failed: bool = Field(
        default=False, description="true면 실패(FAILED) 문단만 다시 번역한다"
    )
    segment_ids: list[uuid.UUID] | None = Field(
        default=None,
        min_length=1,
        max_length=1000,
        description="이 세그먼트들만 번역한다(DONE은 건너뛴다). 이 문서의 세그먼트가 아니면 422",
    )

    @model_validator(mode="after")
    def one_selector(self) -> "FullTranslationRequest":
        if self.retry_failed and self.segment_ids is not None:
            raise ValueError("retry_failed와 segment_ids는 함께 쓸 수 없다")
        return self


SegmentTranslationFailure = Literal[
    "AI_REFUSED",
    "AI_INVALID_RESPONSE",
    "AI_UNAVAILABLE",
    "AI_TIMEOUT",
    "AI_PROVIDER_ERROR",
    "SEGMENT_TOO_LONG",
    "INTERNAL_ERROR",
]


class SegmentTranslationState(BaseModel):
    segment_id: uuid.UUID
    segment_index: int
    status: Literal["PENDING", "DONE", "FAILED"] = Field(
        description="PENDING: 아직 번역하지 않음, DONE: 번역됨(segments API의 translation), "
        "FAILED: 실패(failure_code)"
    )
    failure_code: SegmentTranslationFailure | None = Field(
        description="FAILED일 때의 사유. SEGMENT_TOO_LONG은 AI_PARAGRAPH_MAX_CHARS보다 긴 문단"
    )


class FullTranslationStatus(BaseModel):
    """문서의 전체 번역 진행 상태. 번역문은 GET /documents/{id}/segments의 translation에 있다."""

    document_id: uuid.UUID
    status: Literal["NOT_STARTED", "RUNNING", "STALLED", "PAUSED", "COMPLETED"] = Field(
        description="NOT_STARTED: 요청한 적 없음(재처리로 본문이 바뀐 뒤 포함), RUNNING: 진행 중"
        "(차례를 기다리는 중 포함), STALLED: 진행 기록이 FULL_TRANSLATION_STALE_SECONDS 넘게 없는 "
        "작업(실행하던 서버가 재시작·종료되어 끊김, 다시 요청하면 이어간다), "
        "PAUSED: stop_code 사유로 멈춤(남은 문단은 PENDING), COMPLETED: 마지막 요청의 대상 문단을 "
        "모두 처리함(실패 문단이 있을 수 있다)"
    )
    target_language: str | None = Field(description="번역 언어. NOT_STARTED면 null")
    stop_code: (
        Literal[
            "AI_DAILY_LIMIT",
            "AI_BUSY",
            "AI_UNAVAILABLE",
            "AI_TIMEOUT",
            "AI_PROVIDER_ERROR",
            "INTERNAL_ERROR",
        ]
        | None
    ) = Field(
        description="PAUSED의 사유. AI_DAILY_LIMIT은 일일 한도(resets_at 이후 같은 요청으로 이어서 "
        "번역), 나머지는 공급자 장애·혼잡(잠시 뒤 같은 요청으로 이어서 번역)"
    )
    resets_at: datetime | None = Field(
        description="stop_code가 AI_DAILY_LIMIT일 때 한도 초기화 시각"
    )
    total: int
    done: int
    failed: int
    pending: int
    next_segment_index: int | None = Field(
        description="중단 지점: 아직 번역하지 않은 첫 문단의 segment_index. 없으면 null"
    )
    segments: list[SegmentTranslationState] = Field(description="segment_index 순")


# --- 어휘·복습(PRD 2.5, 2.6) -----------------------------------------------------------------

VocabularyStatus = Literal["NEW", "LEARNING", "MASTERED"]
ReviewRating = Literal["AGAIN", "HARD", "GOOD", "EASY"]
Text = Annotated[str, AfterValidator(reject_nul)]


def reject_nul_in_items(items: list[BaseModel]) -> list[BaseModel]:
    reject_nul_in_json([item.model_dump() for item in items])
    return items


class VocabularyCreate(SelectionRequest):
    """단어 저장 요청: 선택 위치와 POST /ai/word-analysis 응답의 분석 결과(같은 필드 이름).

    분석 응답 객체를 선택 위치와 함께 펼쳐 보내면 된다. 여기 없는 필드(similar_words, context,
    cached 등)는 무시한다. 원문 문장은 클라이언트 값을 받지 않고 서버가 세그먼트에서 만든다.
    selected_text는 한 단어여야 한다(단어 분석과 같은 검사). AI를 부르지 않는다.
    """

    lemma: Annotated[
        str,
        Field(
            min_length=1,
            description="기본형. 같은 사용자의 단어는 기본형을 정규화한 값(NFC, 앞뒤 공백 제거, "
            "소문자)이 같으면 한 단어로 본다",
        ),
        AfterValidator(reject_nul),
    ]
    part_of_speech: Annotated[Text, Field(max_length=32)] | None = None
    contextual_meaning: Text | None = Field(
        default=None, description="이 문맥에서의 의미. 이번 저장의 문맥(contexts)에 저장한다"
    )
    dictionary_definition: Text | None = None
    etymology: Text | None = None
    etymology_uncertain: bool = Field(
        default=False,
        description="어원이 확실하지 않다는 AI 표시. true면 어원을 사실로 단정하지 않는다",
    )
    related_words: Annotated[
        list[RelatedWord], Field(max_length=50), AfterValidator(reject_nul_in_items)
    ] = []
    example_sentences: Annotated[
        list[ExampleSentence], Field(max_length=50), AfterValidator(reject_nul_in_items)
    ] = []
    note: Text | None = Field(default=None, description="사용자 메모")


class VocabularyContextRead(BaseModel):
    """단어가 나온 문맥 하나(출처와 원문 문장)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    document_id: uuid.UUID
    segment_id: uuid.UUID | None = Field(
        description="단어가 나온 세그먼트. 문서를 재처리해 세그먼트가 바뀌면 null"
    )
    start_offset: int | None = Field(
        description="세그먼트 original_text 안의 단어 시작 위치. 유니코드 코드 포인트(Python "
        "문자열 인덱스) 기준이며 JavaScript 문자열 인덱스(UTF-16 코드 단위)와는 BMP 밖 글자가 "
        "있으면 다르다"
    )
    end_offset: int | None = Field(
        description="단어 끝 위치(포함하지 않음). start_offset과 같은 코드 포인트 기준"
    )
    original_sentence: str = Field(description="단어가 든 문장. 서버가 세그먼트 원문에서 만든다")
    contextual_meaning: str | None = Field(description="이 문맥에서의 의미")
    created_at: datetime


class VocabularyRead(BaseModel):
    """저장한 단어(PRD 2.5). 분석 결과는 처음 저장할 때의 값이다."""

    id: uuid.UUID
    term: str = Field(description="처음 저장한 단어(선택 텍스트, 앞뒤 공백 제거)")
    lemma: str = Field(description="기본형")
    part_of_speech: str | None
    dictionary_definition: str | None
    etymology: str | None
    etymology_uncertain: bool
    related_words: list[RelatedWord]
    example_sentences: list[ExampleSentence]
    note: str | None = Field(description="사용자 메모")
    status: VocabularyStatus = Field(
        description="학습 상태. NEW: 신규, LEARNING: 학습 중, MASTERED: 숙달"
    )
    review_step: int = Field(
        description="지금 복습 간격의 단계(0~4, 간격 1·3·7·14·30일). 규칙은 backend/README.md"
    )
    next_review_at: datetime = Field(
        description="다음 복습 시각. 이 시각이 지나면 오늘의 복습에 나온다"
    )
    context_count: int = Field(description="저장한 문맥 수")
    ai_generated: bool = Field(
        default=True,
        description="항상 true. 품사·의미·어원·관련 단어·예문은 AI가 만든 설명이다"
        "(PRD 12장 원칙 6)",
    )
    created_at: datetime


class VocabularyDetail(VocabularyRead):
    contexts: list[VocabularyContextRead] = Field(description="저장한 문맥(저장한 순서)")


class VocabularySaveResult(BaseModel):
    outcome: Literal["CREATED", "CONTEXT_ADDED", "ALREADY_SAVED"] = Field(
        description="CREATED: 새 단어(201), CONTEXT_ADDED: 이미 있는 단어에 문맥만 더함(200), "
        "ALREADY_SAVED: 같은 위치를 이미 저장함(200, 바뀐 것 없음)"
    )
    context_id: uuid.UUID = Field(description="이번 위치의 문맥")
    vocabulary: VocabularyDetail


class VocabularyPage(BaseModel):
    items: list[VocabularyRead]
    total: int = Field(description="필터에 맞는 본인 단어 수")


class ReviewQueue(BaseModel):
    """오늘의 복습: 복습 시각이 지난 본인 단어."""

    items: list[VocabularyDetail] = Field(
        description="복습 시각이 오래된 순으로 최대 daily_limit - done_today개(0 미만이면 0)"
    )
    total_due: int = Field(description="복습 시각이 지난 본인 단어 전체 수(하루 한도와 무관)")
    limit: int = Field(
        description="daily_limit과 같은 값. 하위 호환을 위해 남긴 필드로 daily_limit을 쓴다"
    )
    daily_limit: int = Field(
        description="UTC 하루(00:00 ~ 다음 날 00:00) 누적 복습 한도. "
        "user_preferences.daily_review_limit, 없으면 REVIEW_DAILY_LIMIT"
    )
    done_today: int = Field(description="오늘(UTC) 평가한 본인 복습 수")
    limit_reached: bool = Field(
        description="done_today가 daily_limit 이상이면 true(이때 items는 빈 목록)"
    )


class ReviewCreate(BaseModel):
    vocabulary_id: uuid.UUID
    rating: ReviewRating = Field(
        description="AGAIN: 기억하지 못함, HARD: 어렵게 기억함, GOOD: 생각한 후 기억함, "
        "EASY: 바로 기억함"
    )


class ReviewRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    vocabulary_id: uuid.UUID
    rating: ReviewRating
    reviewed_at: datetime
    next_review_at: datetime
    interval_days: int = Field(description="이번 평가로 정한 복습 간격(일)")


class ReviewResult(BaseModel):
    review: ReviewRead
    vocabulary: VocabularyRead = Field(description="평가를 반영한 단어(학습 상태·다음 복습 시각)")


class VocabularyUpdate(BaseModel):
    """단어의 사용자 메모만 바꾼다. 분석 결과·학습 상태·문맥은 바꾸지 않는다."""

    note: Text | None = Field(description="새 사용자 메모. null이면 메모를 지운다")


# --- 하이라이트·메모(PRD 5.2 annotations, Flow E) -------------------------------------------------

AnnotationColor = Literal["YELLOW", "GREEN", "BLUE", "PINK"]
AnnotationType = Literal["HIGHLIGHT", "NOTE"]


class AnnotationCreate(SelectionRequest):
    """선택 위치에 하이라이트를 저장하고 메모를 붙인다. AI를 부르지 않는다.

    selected_text는 세그먼트 original_text[start_offset:end_offset]와 같아야 한다(코드 포인트 기준).
    같은 위치나 겹치는 위치의 주석도 그대로 따로 저장한다.
    """

    color: AnnotationColor = Field(default="YELLOW", description="하이라이트 색상")
    note: Text | None = Field(
        default=None, description="사용자 메모. 비었거나 공백뿐이면 메모 없음(null)으로 저장한다"
    )


class AnnotationUpdate(BaseModel):
    """보낸 필드만 바꾼다. 위치와 선택 원문은 바꿀 수 없다(지우고 새로 만든다)."""

    color: AnnotationColor | None = Field(
        default=None, description="하이라이트 색상. 보내면 null일 수 없다"
    )
    note: Text | None = Field(
        default=None, description="사용자 메모. null·빈 문자열·공백뿐이면 메모를 지운다"
    )

    @model_validator(mode="after")
    def color_not_null(self) -> "AnnotationUpdate":
        if "color" in self.model_fields_set and self.color is None:
            raise ValueError("color는 null일 수 없다")
        return self


class AnnotationRead(BaseModel):
    """하이라이트와 메모 하나."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    document_id: uuid.UUID
    segment_id: uuid.UUID | None = Field(
        description="선택한 세그먼트. 문서를 재처리해 세그먼트가 바뀌면 null"
    )
    annotation_type: AnnotationType = Field(
        description="서버가 정한다. NOTE: 메모가 있는 주석, HIGHLIGHT: 메모 없는 하이라이트"
    )
    selected_text: str | None = Field(description="선택 원문. API로 만든 주석은 항상 값이 있다")
    start_offset: int | None = Field(
        description="세그먼트 original_text 안의 선택 시작 위치. 유니코드 코드 포인트(Python "
        "문자열 인덱스) 기준이며 JavaScript 문자열 인덱스(UTF-16 코드 단위)와는 BMP 밖 글자가 "
        "있으면 다르다. API로 만든 주석은 항상 값이 있다"
    )
    end_offset: int | None = Field(
        description="선택 끝 위치(포함하지 않음). start_offset과 같은 코드 포인트 기준"
    )
    color: AnnotationColor | None = Field(
        description="하이라이트 색상. API로 만든 주석은 항상 값이 있다"
    )
    note: str | None = Field(description="사용자 메모")
    created_at: datetime


class AnnotationPage(BaseModel):
    items: list[AnnotationRead]
    total: int = Field(description="필터에 맞는 본인 주석 수")


# --- 학습 통계(PRD 2.7, Week 5 학습 통계) -------------------------------------------------------


class VocabularyStatusCounts(BaseModel):
    NEW: int = Field(description="신규")
    LEARNING: int = Field(description="학습 중")
    MASTERED: int = Field(description="숙달")


class VocabularyStats(BaseModel):
    total: int = Field(description="본인 저장 단어 수")
    by_status: VocabularyStatusCounts = Field(description="학습 상태별 저장 단어 수")


class WeeklyReviewStats(BaseModel):
    """이번 주 복습. 주는 UTC 월요일 00:00부터 다음 월요일 00:00 전까지다."""

    week_start: datetime = Field(description="이번 주 시작(UTC 월요일 00:00, 포함)")
    week_end: datetime = Field(description="다음 주 시작(UTC 월요일 00:00, 포함하지 않음)")
    review_count: int = Field(description="이번 주에 기록한 복습 평가 수")
    success_count: int = Field(description="그중 성공(GOOD·EASY) 수")
    success_rate: float | None = Field(
        description="success_count / review_count(0~1). 이번 주 평가가 없으면 null"
    )


class ReadingStats(BaseModel):
    """독서 활동(지금까지 전체). 문서를 지우면 그 문서의 독서 세션도 빠진다."""

    documents_read: int = Field(description="독서 세션을 연 서로 다른 본인 문서 수")
    session_count: int = Field(description="본인 독서 세션 수")


class MissedWordRead(BaseModel):
    vocabulary_id: uuid.UUID
    term: str = Field(description="저장한 단어(표면형)")
    again_count: int = Field(description="지금까지 받은 AGAIN(다시 학습) 평가 수")


class StatsSummary(BaseModel):
    """본인 학습 통계. 사용자의 영어 수준을 진단하지 않으며 기록된 활동만 센다(PRD 2.7)."""

    as_of: datetime = Field(description="집계 기준 시각(UTC)")
    vocabulary: VocabularyStats
    reviews_this_week: WeeklyReviewStats
    reading: ReadingStats
    frequently_missed: list[MissedWordRead] = Field(
        description="AGAIN 평가가 한 번 이상인 단어를 AGAIN 횟수가 많은 순(같으면 단어, id 순)으로 "
        "최대 STATS_MISSED_WORDS_LIMIT개"
    )


# --- 개인별 예문(PRD 2.7 저장 단어를 활용한 예문 생성) ------------------------------------------


class PersonalizedExamplesRequest(BaseModel):
    vocabulary_id: uuid.UUID = Field(description="본인이 저장한 단어")
    target_language: TargetLanguage = Field(default="ko", description="번역 언어(BCP 47)")


class PersonalizedExamplesRead(BaseModel):
    """저장한 단어와 그 문맥을 참고해 AI가 만든 새 예문. 사용자의 영어 수준을 진단하지 않는다."""

    vocabulary_id: uuid.UUID
    term: str = Field(description="저장한 단어(표면형)")
    lemma: str = Field(description="기본형")
    examples: list[PersonalizedExample] = Field(
        description="새 예문(최대 AI_PERSONALIZED_EXAMPLE_COUNT개, 예문·번역 각각 최대 "
        "AI_PERSONALIZED_EXAMPLE_MAX_CHARS자)"
    )
    contexts_used: int = Field(description="참고한 저장 문맥 수(최근 것부터 최대 3개, 없으면 0)")
    ai_generated: bool = Field(
        default=True,
        description="항상 true. AI가 만든 예문이며 검증된 사전 예문이 아니다(PRD 9.3, 12장 원칙 6)",
    )
    cached: bool = Field(description="같은 입력의 저장된 결과를 돌려줬으면 true(AI를 부르지 않음)")
    model: str = Field(description="결과를 만든 모델")
