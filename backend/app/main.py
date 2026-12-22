import logging

import anyio
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.ai import create_provider
from app.ai.gate import AIGate
from app.api.router import api_router
from app.config import Settings, get_settings
from app.db import create_db_engine
from app.errors import register_error_handlers
from app.jwks import JwksCache, jwks_url
from app.storage import create_storage

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    if settings.fetch_allow_private_hosts:
        logger.warning(
            "FETCH_ALLOW_PRIVATE_HOSTS가 켜져 있다: 웹 문서 처리 시 루프백·사설·링크로컬 주소도 "
            "가져온다(SSRF 방어 해제). 로컬 테스트에서만 쓴다."
        )
    app = FastAPI(title="BariRead API")
    # 요청마다 쓰는 DB 엔진과 저장소 어댑터. 둘 다 만들 때 접속하지 않는다.
    app.state.engine = create_db_engine(settings.database_url)
    # public.users 행을 이미 확인한 사용자. 요청마다 DB 왕복(insert+commit)을 하지 않으려는 캐시다.
    app.state.known_user_ids = set()
    app.state.storage = create_storage(settings)
    # SUPABASE_URL이 있으면 비대칭 서명 토큰을 그 프로젝트의 JWKS로 검증한다.
    # 만들 때 조회하지 않고 첫 비대칭 토큰에서 조회한다.
    app.state.jwks = JwksCache(jwks_url(settings.supabase_url)) if settings.supabase_url else None
    # AI 공급자. anthropic인데 ANTHROPIC_API_KEY가 없으면 여기서 실패해 앱이 시작되지 않는다.
    app.state.ai_provider = create_provider(settings)
    # 프로세스 전체·사용자별 동시 AI 호출 상한(넘으면 503 AI_BUSY). 전체 번역은 대화형 호출 몫을
    # 남겨 둔다.
    app.state.ai_gate = AIGate(
        settings.ai_max_concurrent_calls,
        settings.ai_max_concurrent_calls_per_user,
        settings.ai_reserved_interactive_calls,
    )
    # 문서 처리 전용 스레드 한도. 동기 엔드포인트가 쓰는 기본 스레드 풀과 따로 센다.
    app.state.processing_limiter = anyio.CapacityLimiter(settings.processing_concurrency)
    # 전체 번역 작업 전용 스레드 한도(FULL_TRANSLATION_MAX_JOBS). 나머지 작업은 차례를 기다린다.
    app.state.translation_limiter = anyio.CapacityLimiter(settings.full_translation_max_jobs)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        # 웹이 AI_BUSY·AI_DAILY_LIMIT의 Retry-After로 다시 시도할 시각을 안내한다.
        expose_headers=["Retry-After"],
    )

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    app.include_router(api_router, prefix="/api/v1")
    register_error_handlers(app)
    return app


app = create_app()
