from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_router
from app.config import Settings, get_settings
from app.db import create_db_engine
from app.errors import register_error_handlers
from app.storage import create_storage


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    app = FastAPI(title="BariRead API")
    # 요청마다 쓰는 DB 엔진과 저장소 어댑터. 둘 다 만들 때 접속하지 않는다.
    app.state.engine = create_db_engine(settings.database_url)
    app.state.storage = create_storage(settings)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    app.include_router(api_router, prefix="/api/v1")
    register_error_handlers(app)
    return app


app = create_app()
