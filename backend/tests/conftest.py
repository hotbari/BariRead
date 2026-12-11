import os
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.engine import URL

# app.main은 import 시점에 설정을 읽어 앱을 만든다. 개발자의 backend/.env나 셸 환경과
# 무관하게 테스트가 돌도록 import 전에 테스트용 값을 넣는다(환경변수가 .env보다 우선한다).
os.environ["SUPABASE_JWT_SECRET"] = "test-jwt-secret-at-least-32-bytes-long!!"

from app.config import Settings, get_settings  # noqa: E402
from app.main import create_app  # noqa: E402
from tests.postgres import (  # noqa: E402
    find_pg_bin,
    fresh_database,
    libpq_dsn,
    server_url_from_env,
    temporary_cluster,
    upgrade,
    wait_until_ready,
)
from tests.tokens import SECRET  # noqa: E402


@pytest.fixture(scope="session")
def pg_server(tmp_path_factory: pytest.TempPathFactory) -> Iterator[URL]:
    """테스트 세션 동안 쓸 Postgres 서버의 관리용 URL."""
    if (url := server_url_from_env()) is not None:
        wait_until_ready(url)
        yield url
        return
    pg_bin = find_pg_bin()
    if pg_bin is None:
        pytest.fail(
            "Postgres 바이너리(initdb, pg_ctl)를 찾지 못했다. PostgreSQL을 설치하거나 "
            "PG_BIN(바이너리 디렉터리) 또는 TEST_DATABASE_URL을 지정한다.",
            pytrace=False,
        )
    with temporary_cluster(pg_bin, tmp_path_factory.mktemp("pg")) as url:
        wait_until_ready(url)
        yield url


@pytest.fixture(scope="module")
def app_db(pg_server: URL) -> Iterator[URL]:
    """모듈 하나가 공유하는, 마이그레이션을 마친 database.

    테스트마다 새 사용자 id를 써서 데이터를 가른다.
    """
    with fresh_database(pg_server) as db_url:
        upgrade(db_url)
        yield db_url


@dataclass
class Api:
    client: TestClient
    app: FastAPI
    settings: Settings
    dsn: str
    storage_dir: Path


# 크기 제한 테스트가 큰 파일을 만들지 않도록 작게 둔다.
TEST_MAX_UPLOAD_BYTES = 4096


@pytest.fixture
def api(app_db: URL, tmp_path: Path) -> Iterator[Api]:
    """실제 Postgres와 임시 디렉터리 로컬 저장소에 붙은 앱."""
    storage_dir = tmp_path / "storage"
    settings = Settings(
        _env_file=None,
        supabase_jwt_secret=SECRET,
        database_url=app_db.render_as_string(hide_password=False),
        storage_dir=str(storage_dir),
        max_upload_bytes=TEST_MAX_UPLOAD_BYTES,
    )
    app = create_app(settings)
    app.dependency_overrides[get_settings] = lambda: settings
    try:
        with TestClient(app) as client:
            yield Api(client, app, settings, libpq_dsn(app_db), storage_dir)
    finally:
        app.state.engine.dispose()
