"""PRD 5.2 데이터 모델.

스키마의 원본은 alembic/versions의 마이그레이션이며, 이 모델은 같은 스키마를 ORM으로 표현한다.
tests/test_migrations.py가 둘의 차이를 검사한다.

- 시각 컬럼은 PRD의 TIMESTAMP를 timestamptz로 둔다
  (클라이언트 시간대와 무관하게 같은 시점을 가리키도록).
- users.id는 Supabase auth.users.id와 같은 값이다. auth.users로의 FK는 auth 스키마가 있을 때만
  마이그레이션이 직접 걸며, auth 스키마는 이 메타데이터에 없으므로 모델에는 선언하지 않는다.
"""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

DOCUMENT_STATUSES = ("UPLOADED", "PROCESSING", "READY", "FAILED")
DOCUMENT_TYPES = ("PDF", "WEB")
# PRD 2.5 학습 상태: 신규, 학습 중, 숙달
VOCABULARY_STATUSES = ("NEW", "LEARNING", "MASTERED")
REVIEW_RATINGS = ("AGAIN", "HARD", "GOOD", "EASY")
ANNOTATION_TYPES = ("HIGHLIGHT", "NOTE")
# 하이라이트 색상
ANNOTATION_COLORS = ("YELLOW", "GREEN", "BLUE", "PINK")
# 전체 번역에서 세그먼트(문단)의 번역 상태. NULL은 아직 번역하지 않음(대기)
SEGMENT_TRANSLATION_STATUSES = ("DONE", "FAILED")
# 전체 번역 작업의 상태
FULL_TRANSLATION_STATUSES = ("RUNNING", "PAUSED", "COMPLETED")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class Base(DeclarativeBase):
    pass


def _uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )


def _created_at() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = _created_at()


class UserPreference(Base):
    __tablename__ = "user_preferences"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    source_language: Mapped[str] = mapped_column(String(16), nullable=False, server_default="en")
    target_language: Mapped[str] = mapped_column(String(16), nullable=False, server_default="ko")
    learning_goal: Mapped[str | None] = mapped_column(String(255))
    daily_review_limit: Mapped[int | None] = mapped_column(Integer)
    proficiency_level: Mapped[str | None] = mapped_column(String(32))

    __table_args__ = (
        CheckConstraint("daily_review_limit > 0", name="ck_user_preferences_daily_review_limit"),
    )


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[uuid.UUID] = _uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(Text, nullable=False)
    author: Mapped[str | None] = mapped_column(Text)
    source_url: Mapped[str | None] = mapped_column(Text)
    file_path: Mapped[str | None] = mapped_column(Text)
    document_type: Mapped[str] = mapped_column(String(16), nullable=False)
    source_language: Mapped[str | None] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="UPLOADED")
    created_at: Mapped[datetime] = _created_at()
    # 업로드한 PDF 파일의 SHA-256(소문자 hex). 웹 문서는 NULL
    content_hash: Mapped[str | None] = mapped_column(String(64))
    # 본문 추출이 FAILED일 때의 사유 코드(app.extraction.FailureCode)와 사용자에게 보여 줄 문장
    failure_code: Mapped[str | None] = mapped_column(String(32))
    failure_message: Mapped[str | None] = mapped_column(Text)
    # 마지막으로 PROCESSING이 된 시각. 오래된 PROCESSING(서버 재시작 등)을 가려 재처리를 허용한다.
    processing_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # 웹 아티클의 발행일(추출할 수 있을 때)
    published_date: Mapped[date | None] = mapped_column(Date)
    # title을 사용자가 정하지 않아 기본값(파일 이름·URL)이나 추출한 메타데이터로 채웠는가.
    # True일 때만 추출 결과의 제목으로 바꾼다.
    title_is_default: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    # author도 같다. 사용자가 정하거나 지운(PATCH null) 작성자는 추출 결과로 바꾸지 않는다.
    author_is_default: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )

    __table_args__ = (
        CheckConstraint(_in("document_type", DOCUMENT_TYPES), name="ck_documents_document_type"),
        CheckConstraint(_in("status", DOCUMENT_STATUSES), name="ck_documents_status"),
        # PRD 2.2 중복 등록 감지: 같은 사용자는 같은 파일·같은 URL을 한 번만 등록한다.
        # 다른 사용자는 같은 파일을 따로 등록할 수 있다. 중복 조회도 이 인덱스가 맡는다.
        Index(
            "uq_documents_user_content_hash",
            "user_id",
            "content_hash",
            unique=True,
            postgresql_where=text("content_hash IS NOT NULL"),
        ),
        Index(
            "uq_documents_user_source_url",
            "user_id",
            "source_url",
            unique=True,
            postgresql_where=text("source_url IS NOT NULL"),
        ),
    )


class DocumentContent(Base):
    __tablename__ = "document_contents"

    id: Mapped[uuid.UUID] = _uuid_pk()
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    content: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = _created_at()


class DocumentSegment(Base):
    __tablename__ = "document_segments"

    id: Mapped[uuid.UUID] = _uuid_pk()
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), nullable=False
    )
    segment_index: Mapped[int] = mapped_column(Integer, nullable=False)
    page_number: Mapped[int | None] = mapped_column(Integer)
    original_text: Mapped[str] = mapped_column(Text, nullable=False)
    translation: Mapped[str | None] = mapped_column(Text)
    start_offset: Mapped[int | None] = mapped_column(Integer)
    end_offset: Mapped[int | None] = mapped_column(Integer)
    # 전체 번역 상태(DONE·FAILED, 대기는 NULL)와 실패 코드. translation은 DONE일 때의 번역문이다.
    translation_status: Mapped[str | None] = mapped_column(String(16))
    translation_failure_code: Mapped[str | None] = mapped_column(String(32))
    # 문단 글자 대부분이 굵게·기울임인가(PDF 추출만 채운다). 번역문을 같은 서식으로 보여 준다.
    bold: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    italic: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))

    __table_args__ = (
        # 문서 내 순서는 유일하며, 이 제약의 인덱스가 document_id 조회도 맡는다.
        UniqueConstraint("document_id", "segment_index", name="uq_document_segments_order"),
        CheckConstraint(
            _in("translation_status", SEGMENT_TRANSLATION_STATUSES),
            name="ck_document_segments_translation_status",
        ),
    )


class Translation(Base):
    __tablename__ = "translations"

    id: Mapped[uuid.UUID] = _uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    document_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    segment_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("document_segments.id", ondelete="SET NULL"), index=True
    )
    source_text: Mapped[str] = mapped_column(Text, nullable=False)
    translated_text: Mapped[str] = mapped_column(Text, nullable=False)
    source_language: Mapped[str] = mapped_column(String(16), nullable=False)
    target_language: Mapped[str] = mapped_column(String(16), nullable=False)
    model: Mapped[str | None] = mapped_column(String(100))
    created_at: Mapped[datetime] = _created_at()
    # 선택 영역 번역의 캐시 키(app/services/translation.py). 사용자·문서·세그먼트·언어쌍·모델·
    # effort·프롬프트 버전·원문·문맥의 SHA-256
    cache_key: Mapped[str | None] = mapped_column(String(64))
    prompt_version: Mapped[str | None] = mapped_column(String(32))
    # 용어 설명(app.ai.prompts.TermNote 목록)과 번역에 쓴 문맥(app.ai.context.AnalysisContext)
    terms: Mapped[Any] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    context: Mapped[Any | None] = mapped_column(JSONB)

    __table_args__ = (
        # 같은 입력은 사용자마다 한 행. 이 제약의 인덱스가 캐시 조회도 맡는다.
        UniqueConstraint("user_id", "cache_key", name="uq_translations_user_cache_key"),
    )


class FullTranslationJob(Base):
    """문서의 전체 번역 작업(PRD 2.4). 문서마다 한 행이며 마지막 요청의 진행 상태를 담는다.

    문단별 결과·상태는 document_segments(translation, translation_status)에 있다. run_id는 지금
    작업을 맡은 실행의 표시이고, 멈춘 작업(서버 재시작 등)을 다시 요청하면 새 값으로 바뀌어 이전
    실행이 결과를 쓰지 못한다(app/services/full_translation.py).
    """

    __tablename__ = "full_translation_jobs"

    id: Mapped[uuid.UUID] = _uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), nullable=False
    )
    target_language: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    # PAUSED의 사유(AI_DAILY_LIMIT 등)와, 일일 한도면 초기화 시각
    stop_code: Mapped[str | None] = mapped_column(String(32))
    resets_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # 실행이 마지막으로 진행을 기록한 시각. 오래되면 멈춘 작업으로 본다.
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (
        UniqueConstraint("document_id", name="uq_full_translation_jobs_document"),
        CheckConstraint(
            _in("status", FULL_TRANSLATION_STATUSES), name="ck_full_translation_jobs_status"
        ),
    )


class Vocabulary(Base):
    __tablename__ = "vocabulary"

    id: Mapped[uuid.UUID] = _uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    term: Mapped[str] = mapped_column(String(255), nullable=False)
    lemma: Mapped[str | None] = mapped_column(String(255))
    part_of_speech: Mapped[str | None] = mapped_column(String(32))
    definition: Mapped[str | None] = mapped_column(Text)
    etymology: Mapped[str | None] = mapped_column(Text)
    related_words: Mapped[Any | None] = mapped_column(JSONB)
    example_sentences: Mapped[Any | None] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="NEW")
    next_review_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = _created_at()
    # 중복 판단 키: 기본형을 NFC 정규화·앞뒤 공백 제거·소문자로 바꾼 값(app/services/vocabulary.py)
    normalized_lemma: Mapped[str] = mapped_column(String(255), nullable=False)
    # 사용자 메모
    note: Mapped[str | None] = mapped_column(Text)
    # 어원이 확실하지 않다는 AI의 표시(PRD 9.3). true면 etymology를 사실로 단정하지 않는다.
    etymology_uncertain: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    # 지금 복습 간격의 단계 번호(0부터, app/services/spaced_repetition.py의 INTERVAL_DAYS 위치)
    review_step: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))

    __table_args__ = (
        # PRD 2.5: 같은 단어(기본형)는 사용자당 한 행이고 문맥은 vocabulary_contexts에 쌓는다.
        # 이 제약의 인덱스가 user_id 조회도 맡는다.
        UniqueConstraint("user_id", "normalized_lemma", name="uq_vocabulary_user_normalized_lemma"),
        CheckConstraint(_in("status", VOCABULARY_STATUSES), name="ck_vocabulary_status"),
        CheckConstraint("review_step >= 0", name="ck_vocabulary_review_step"),
        # 오늘의 복습: user_id로 거르고 next_review_at 순으로 읽는다.
        Index("ix_vocabulary_user_id_next_review_at", "user_id", "next_review_at"),
    )


class VocabularyContext(Base):
    __tablename__ = "vocabulary_contexts"

    id: Mapped[uuid.UUID] = _uuid_pk()
    vocabulary_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("vocabulary.id", ondelete="CASCADE"), nullable=False, index=True
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    segment_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("document_segments.id", ondelete="SET NULL"), index=True
    )
    original_sentence: Mapped[str] = mapped_column(Text, nullable=False)
    contextual_meaning: Mapped[str | None] = mapped_column(Text)
    # 세그먼트 original_text 안의 단어 위치(코드 포인트 기준, 끝은 포함하지 않음)
    start_offset: Mapped[int | None] = mapped_column(Integer)
    end_offset: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (
        # 같은 단어를 같은 위치에서 다시 저장해도 문맥은 한 행이다.
        UniqueConstraint(
            "vocabulary_id", "segment_id", "start_offset", name="uq_vocabulary_contexts_position"
        ),
    )


class VocabularyReview(Base):
    __tablename__ = "vocabulary_reviews"

    id: Mapped[uuid.UUID] = _uuid_pk()
    vocabulary_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("vocabulary.id", ondelete="CASCADE"), nullable=False
    )
    rating: Mapped[str] = mapped_column(String(8), nullable=False)
    reviewed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    next_review_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    interval_days: Mapped[int] = mapped_column(Integer, nullable=False)

    __table_args__ = (
        CheckConstraint(_in("rating", REVIEW_RATINGS), name="ck_vocabulary_reviews_rating"),
        CheckConstraint("interval_days >= 0", name="ck_vocabulary_reviews_interval_days"),
        Index("ix_vocabulary_reviews_vocabulary_id_reviewed_at", "vocabulary_id", "reviewed_at"),
    )


class Annotation(Base):
    __tablename__ = "annotations"

    id: Mapped[uuid.UUID] = _uuid_pk()
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    segment_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("document_segments.id", ondelete="SET NULL"), index=True
    )
    annotation_type: Mapped[str] = mapped_column(String(16), nullable=False)
    selected_text: Mapped[str | None] = mapped_column(Text)
    note: Mapped[str | None] = mapped_column(Text)
    color: Mapped[str | None] = mapped_column(String(32))
    created_at: Mapped[datetime] = _created_at()
    # 세그먼트 original_text 안의 선택 위치(코드 포인트 기준, 끝은 포함하지 않음)
    start_offset: Mapped[int | None] = mapped_column(Integer)
    end_offset: Mapped[int | None] = mapped_column(Integer)

    __table_args__ = (
        CheckConstraint(
            _in("annotation_type", ANNOTATION_TYPES), name="ck_annotations_annotation_type"
        ),
        CheckConstraint(_in("color", ANNOTATION_COLORS), name="ck_annotations_color"),
    )


class ReadingSession(Base):
    __tablename__ = "reading_sessions"

    id: Mapped[uuid.UUID] = _uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_position: Mapped[Any | None] = mapped_column(JSONB)

    __table_args__ = (
        CheckConstraint(
            "ended_at IS NULL OR ended_at >= started_at", name="ck_reading_sessions_period"
        ),
    )


class AIUsage(Base):
    """AI 요청 한 번의 사용량(PRD 6.4 토큰 사용량 기록, 사용자별 일일 사용량 제한).

    공급자를 부르기 전에 토큰 0으로 넣어 한도 자리를 잡고(app/services/ai.py), 호출이 끝나면 토큰을
    채운다. 토큰을 돌려받지 못한 실패는 no_response=true로 남긴다. 검증 실패 재시도까지 한
    요청의 토큰을 합쳐 한 행에 둔다. 캐시 적중은 cache_hit=true, 토큰 0으로 남기며 일일 한도에
    세지 않는다.
    """

    __tablename__ = "ai_usage"

    id: Mapped[uuid.UUID] = _uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    # word_analysis, sentence_analysis, translation, full_translation, personalized_examples
    # (app.ai.provider.AIKind)
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    model: Mapped[str] = mapped_column(String(100), nullable=False)
    input_tokens: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    output_tokens: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    cache_hit: Mapped[bool] = mapped_column(Boolean, nullable=False)
    created_at: Mapped[datetime] = _created_at()
    # 공급자가 토큰을 돌려주지 않은 실패(연결 실패·5xx·시간 초과). 공급자가 처리·청구했을 수
    # 있으므로 지우지 않고 남겨, 하루 허용분(AI_DAILY_NO_RESPONSE_ALLOWANCE)을 넘으면 한도에 센다.
    no_response: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))

    __table_args__ = (
        CheckConstraint("input_tokens >= 0 AND output_tokens >= 0", name="ck_ai_usage_tokens"),
        # 오늘(UTC) 사용량: user_id로 거르고 created_at 범위로 센다.
        Index("ix_ai_usage_user_id_created_at", "user_id", "created_at"),
    )


class AICache(Base):
    """AI 결과 캐시(PRD 6.4 동일 입력은 캐시 활용). 사용자별이며 다른 사용자와 공유하지 않는다.

    cache_key는 사용자·종류·모델·프롬프트 버전·목표 언어·입력(선택 텍스트·문맥 등)의 SHA-256이다.
    행은 결과를 만든 원천 하나에 묶인다: 단어·문장 분석은 문서(document_id), 개인별 예문은 저장
    단어(vocabulary_id). 원천을 지우면 그 캐시도 지워진다.
    """

    __tablename__ = "ai_cache"

    id: Mapped[uuid.UUID] = _uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    document_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    vocabulary_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("vocabulary.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    cache_key: Mapped[str] = mapped_column(String(64), nullable=False)
    model: Mapped[str] = mapped_column(String(100), nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(32), nullable=False)
    result: Mapped[Any] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (
        # 이 제약의 인덱스가 캐시 조회도 맡는다.
        UniqueConstraint("user_id", "cache_key", name="uq_ai_cache_user_key"),
        CheckConstraint(
            "num_nonnulls(document_id, vocabulary_id) = 1", name="ck_ai_cache_one_source"
        ),
    )
