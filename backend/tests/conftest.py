import os
import socket
from collections.abc import Callable, Iterator
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from ipaddress import IPv4Address, ip_address
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.engine import URL

# app.main은 import 시점에 설정을 읽어 앱을 만든다. 개발자의 backend/.env나 셸 환경과
# 무관하게 테스트가 돌도록 import 전에 테스트용 값을 넣는다(환경변수가 .env보다 우선한다).
os.environ["SUPABASE_JWT_SECRET"] = "test-jwt-secret-at-least-32-bytes-long!!"
# 테스트는 실제 AI 공급자를 부르지 않는다. 앱마다 결정론적 FakeProvider를 쓴다.
os.environ["AI_PROVIDER"] = "fake"

from app.config import Settings, get_settings  # noqa: E402
from app.extraction import fetch  # noqa: E402
from app.main import create_app  # noqa: E402
from tests.local_site import LocalSite  # noqa: E402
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


def _is_numeric_address(host: str) -> bool:
    """DNS를 거치지 않고 해석되는 주소(IP 리터럴, 127.1 같은 축약 IPv4 표기)인가."""
    try:
        ip_address(host)
    except ValueError:
        try:
            socket.inet_aton(host)
        except OSError:
            return False
    return True


@pytest.fixture(autouse=True)
def no_external_dns(monkeypatch: pytest.MonkeyPatch) -> None:
    """웹 문서 처리가 외부 네트워크로 나가지 않게 IP 리터럴과 localhost만 해석한다.

    등록한 URL(https://example.com 등)은 백그라운드 처리에서 FETCH_FAILED로 끝난다.
    """
    real_resolve = fetch.resolve_host

    def resolve(host: str, port: int) -> list[str]:
        if host != "localhost" and not _is_numeric_address(host):
            raise socket.gaierror(socket.EAI_NONAME, f"테스트는 외부 DNS를 쓰지 않는다: {host}")
        return real_resolve(host, port)

    monkeypatch.setattr(fetch, "resolve_host", resolve)


@pytest.fixture
def public_test_server(monkeypatch: pytest.MonkeyPatch, site: LocalSite) -> None:
    """로컬 테스트 서버(127.0.0.1과 그 포트) 하나만 공인 사이트처럼 취급한다.

    다른 주소·포트는 실제 정책으로 검사한다. "공인 사이트가 내부 주소로 리다이렉트하는" 상황을
    로컬 서버로 만들 때 쓴다.
    """
    real = fetch.is_public_address
    test_ip = IPv4Address("127.0.0.1")
    monkeypatch.setattr(fetch, "is_public_address", lambda ip: ip == test_ip or real(ip))
    monkeypatch.setattr(fetch, "ALLOWED_PORTS", fetch.ALLOWED_PORTS | {site.port})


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


@contextmanager
def running_api(app_db: URL, storage_dir: Path, **overrides: Any) -> Iterator[Api]:
    """실제 Postgres와 storage_dir 로컬 저장소에 붙은 앱. overrides는 Settings 값을 바꾼다."""
    settings = Settings(
        _env_file=None,
        **{
            "supabase_jwt_secret": SECRET,
            "database_url": app_db.render_as_string(hide_password=False),
            "storage_dir": str(storage_dir),
            "max_upload_bytes": TEST_MAX_UPLOAD_BYTES,
            # 기존 전체 번역 테스트는 문단마다 호출한다고 가정한다. 묶기 테스트가 값을 바꾼다.
            "full_translation_chunk_chars": 0,
            **overrides,
        },
    )
    app = create_app(settings)
    app.dependency_overrides[get_settings] = lambda: settings
    try:
        with TestClient(app) as client:
            yield Api(client, app, settings, libpq_dsn(app_db), storage_dir)
    finally:
        app.state.engine.dispose()


@pytest.fixture
def api(app_db: URL, tmp_path: Path) -> Iterator[Api]:
    """실제 Postgres와 임시 디렉터리 로컬 저장소에 붙은 앱."""
    with running_api(app_db, tmp_path / "storage") as api:
        yield api


@pytest.fixture
def make_api(app_db: URL, tmp_path: Path) -> Iterator[Callable[..., Api]]:
    """설정을 바꾼 앱을 만든다. 예: make_api(fetch_allow_private_hosts=True)"""
    with ExitStack() as stack:

        def make(**overrides: Any) -> Api:
            return stack.enter_context(running_api(app_db, tmp_path / "storage", **overrides))

        yield make


@pytest.fixture
def site() -> Iterator[LocalSite]:
    """루프백에서 도는 테스트용 웹 서버(tests/local_site.py)."""
    with LocalSite() as running:
        yield running
