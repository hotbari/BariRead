from functools import lru_cache
from typing import Literal

import httpx
from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """환경변수(또는 backend/.env)에서 읽는 앱 설정."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/bariread"
    # Supabase JWT Secret(레거시 HS256 공유 비밀). 있으면 HS256 토큰을 검증하며
    # 32자 이상이어야 한다.
    # 이 값과 SUPABASE_URL(JWKS 검증)이 둘 다 비어 있으면 기동 시점에 실패시킨다.
    supabase_jwt_secret: SecretStr = SecretStr("")
    # 쉼표로 구분한 origin 목록. 예: "http://localhost:3000,https://app.example.com"
    cors_origins: str = "http://localhost:3000"

    # 업로드 PDF의 최대 크기(바이트). 기본 50MB.
    max_upload_bytes: int = Field(default=50 * 1024 * 1024, gt=0)
    # 원본 파일 저장소. local: storage_dir 아래 디스크, supabase: Supabase Storage 버킷
    storage_backend: Literal["local", "supabase"] = "local"
    # 상대 경로는 서버를 실행한 디렉터리(보통 backend/) 기준이다.
    storage_dir: str = "storage"
    # Supabase 프로젝트 URL. 있으면 그 프로젝트의 JWKS로 비대칭 서명(ES256·RS256) 토큰을 검증하고,
    # STORAGE_BACKEND=supabase면 Storage 접속에도 쓴다.
    supabase_url: str = ""
    supabase_service_role_key: SecretStr = SecretStr("")
    supabase_storage_bucket: str = "documents"

    # 웹 아티클 가져오기. 연결·읽기 타임아웃이자 응답 하나(연결부터 본문 끝까지)의 시간 상한(초)
    fetch_timeout_seconds: float = Field(default=15.0, gt=0)
    # 가져올 웹 페이지의 최대 크기(바이트). 기본 5MB
    fetch_max_bytes: int = Field(default=5 * 1024 * 1024, gt=0)
    # 루프백·사설·링크로컬 등 내부 주소 가져오기를 허용한다. 로컬 테스트 서버용이며
    # 운영에서는 켜지 않는다.
    fetch_allow_private_hosts: bool = False
    # PROCESSING이 된 지 이 시간(초)이 지나면 멈춘 처리(서버 재시작 등)로 보고 재처리를 허용한다.
    processing_stale_seconds: int = Field(default=900, gt=0)
    # 한 프로세스에서 동시에 처리(본문 추출)하는 문서 수. 나머지는 차례를 기다린다.
    processing_concurrency: int = Field(default=4, gt=0)
    # 사용자 한 명이 동시에 가질 수 있는 미완료(UPLOADED·PROCESSING) 문서 수.
    # 넘으면 등록·재처리가 429다.
    processing_max_pending_per_user: int = Field(default=10, gt=0)

    # AI 공급자. anthropic(기본) 또는 fake(결정론적 가짜 응답, 키 불필요·네트워크 없음)
    ai_provider: Literal["anthropic", "fake"] = "anthropic"
    # anthropic일 때 필요하다. 서버에만 두며 로그에 남기지 않는다. 없으면 앱이 시작되지 않는다.
    anthropic_api_key: SecretStr = SecretStr("")
    ai_model: str = Field(default="claude-haiku-5-5", min_length=1)
    # 모델이 생각하는 깊이(output_config.effort). 분석은 짧은 구조화 응답이라 low로 둔다.
    ai_effort: Literal["low", "medium", "high", "xhigh", "max"] = "low"
    # 공급자 호출 한 번의 시간 상한(초). 넘으면 504
    ai_timeout_seconds: float = Field(default=30.0, gt=0)
    # 선택 텍스트 최대 글자 수. 넘으면 413
    ai_word_max_chars: int = Field(default=64, gt=0)
    ai_sentence_max_chars: int = Field(default=1000, gt=0)
    # 선택 영역 번역의 선택 텍스트 최대 글자 수. 넘으면 413
    ai_translation_max_chars: int = Field(default=2000, gt=0)
    # 전체 번역에서 문단(세그먼트) 하나의 최대 글자 수. 넘는 문단은 AI에 보내지 않고 실패로 둔다.
    ai_paragraph_max_chars: int = Field(default=4000, gt=0)
    # 개인별 예문: 한 번에 만드는 예문 수와 예문·번역 하나의 최대 글자 수. 글자 수를 넘는 예문이
    # 있으면 검증 실패로 보고 다시 부른다(단어·문장 분석의 검증 실패와 같다).
    ai_personalized_example_count: int = Field(default=3, gt=0, le=10)
    ai_personalized_example_max_chars: int = Field(default=200, gt=0)
    # 사용자 한 명이 UTC 하루에 할 수 있는 AI 호출(캐시 적중 제외) 수. 넘으면 429
    ai_daily_request_limit: int = Field(default=200, gt=0)
    # 공급자가 토큰을 돌려주지 않은 실패(연결 실패·5xx·시간 초과)를 하루 이만큼까지는 한도에 세지
    # 않는다. 넘는 실패는 한도에 센다.
    ai_daily_no_response_allowance: int = Field(default=20, ge=0)
    # 한 프로세스에서 동시에 진행하는 AI 호출 수(전체, 사용자별). 넘으면 503 AI_BUSY
    ai_max_concurrent_calls: int = Field(default=16, gt=0)
    ai_max_concurrent_calls_per_user: int = Field(default=4, gt=0)
    # 전체 번역(배경 호출)이 위 두 상한 각각에서 비워 두는 대화형 호출 자리 수. 두 상한보다 작아야
    # 한다(같거나 크면 전체 번역이 호출 자리를 얻지 못한다).
    ai_reserved_interactive_calls: int = Field(default=1, ge=0)

    # 전체 번역: 문서 하나에서 동시에 번역하는 문단 수
    full_translation_concurrency: int = Field(default=2, gt=0)
    # 전체 번역에서 이어진 문단을 한 번의 AI 호출로 묶을 때 묶음의 목표 글자 수.
    # 0이면 문단마다 호출한다.
    full_translation_chunk_chars: int = Field(default=1200, ge=0)
    # 한 프로세스에서 동시에 도는 전체 번역 작업 수. 나머지는 차례를 기다린다.
    full_translation_max_jobs: int = Field(default=2, gt=0)
    # 진행 기록(heartbeat)이 이 시간(초) 넘게 없는 RUNNING 작업은 멈춘 것으로 보고 재요청을 받는다.
    # 문단 하나의 최악 처리 시간(호출 자리 대기 60초 + AI_TIMEOUT_SECONDS의 네 배)보다 길게 둔다.
    full_translation_stale_seconds: int = Field(default=300, gt=0)

    # 단어 저장: 문맥상 의미·사전적 의미·어원·메모 각각과 관련 단어·예문 목록(JSON으로 쓴 길이)의
    # 최대 글자 수. 넘으면 413. 단어(selected_text)와 기본형(lemma)은 AI_WORD_MAX_CHARS를 따른다.
    vocabulary_max_chars: int = Field(default=4000, gt=0)
    # 하이라이트·메모: 선택 원문(selected_text)과 메모(note)의 최대 글자 수. 넘으면 413
    annotation_text_max_chars: int = Field(default=2000, gt=0)
    annotation_note_max_chars: int = Field(default=4000, gt=0)
    # 오늘의 복습 UTC 하루 누적 한도(단어 수). user_preferences.daily_review_limit이 있으면 그 값.
    review_daily_limit: int = Field(default=20, gt=0)
    # 학습 통계: 자주 틀리는 단어(AGAIN 횟수 상위)로 돌려주는 최대 단어 수
    stats_missed_words_limit: int = Field(default=10, gt=0)

    @field_validator("database_url")
    @classmethod
    def use_psycopg_driver(cls, value: str) -> str:
        # Supabase 대시보드가 주는 postgres:// 또는 postgresql:// URL을 psycopg 3 드라이버로 맞춘다.
        for prefix in ("postgres://", "postgresql://"):
            if value.startswith(prefix):
                return "postgresql+psycopg://" + value.removeprefix(prefix)
        return value

    @field_validator("supabase_jwt_secret")
    @classmethod
    def jwt_secret_long_enough(cls, value: SecretStr) -> SecretStr:
        # 비어 있으면 HS256 검증을 끈다. 짧은 값은 잘못 붙여 넣은 것으로 보고
        # 기동 시점에 실패시킨다.
        if value.get_secret_value() and len(value.get_secret_value()) < 32:
            raise ValueError("SUPABASE_JWT_SECRET은 32자 이상이어야 한다")
        return value

    @field_validator("supabase_url")
    @classmethod
    def supabase_url_is_https(cls, value: str) -> str:
        # JWKS(토큰 검증 공개 키)를 받아 오는 주소다. http면 중간자가 키를 바꿔 끼울 수 있으므로
        # https만 받는다. http는 로컬 테스트 서버(루프백)만 허용한다.
        if not value:
            return value
        try:
            url = httpx.URL(value)
        except httpx.InvalidURL as exc:
            raise ValueError(f"SUPABASE_URL을 해석하지 못했다: {exc}") from exc
        loopback = url.scheme == "http" and url.host in ("localhost", "127.0.0.1", "::1")
        if not url.host or not (url.scheme == "https" or loopback):
            raise ValueError(
                "SUPABASE_URL은 https://<ref>.supabase.co 형식이어야 한다"
                "(http는 localhost·127.0.0.1·::1만 허용)"
            )
        return value

    @model_validator(mode="after")
    def require_token_verification_key(self) -> "Settings":
        # .env.example을 그대로 복사한 빈 값은 요청 시 401이 아니라 기동 시점에 실패해야 한다.
        if not (self.supabase_jwt_secret.get_secret_value() or self.supabase_url):
            raise ValueError(
                "토큰 검증 키가 없다: SUPABASE_JWT_SECRET(HS256)이나 SUPABASE_URL(JWKS) 중 "
                "하나 이상이 필요하다"
            )
        return self

    @model_validator(mode="after")
    def require_supabase_storage_settings(self) -> "Settings":
        # Supabase Storage를 고르고 접속 정보를 비워 두면 업로드 시점이 아니라
        # 기동 시점에 실패시킨다.
        if self.storage_backend == "supabase" and not (
            self.supabase_url and self.supabase_service_role_key.get_secret_value()
        ):
            raise ValueError(
                "STORAGE_BACKEND=supabase에는 SUPABASE_URL과 SUPABASE_SERVICE_ROLE_KEY가 필요하다"
            )
        return self

    @model_validator(mode="after")
    def leave_room_for_background_calls(self) -> "Settings":
        if self.ai_reserved_interactive_calls >= min(
            self.ai_max_concurrent_calls, self.ai_max_concurrent_calls_per_user
        ):
            raise ValueError(
                "AI_RESERVED_INTERACTIVE_CALLS는 AI_MAX_CONCURRENT_CALLS와 "
                "AI_MAX_CONCURRENT_CALLS_PER_USER보다 작아야 한다"
            )
        return self

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
