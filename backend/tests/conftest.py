import os
from collections.abc import Iterator

import pytest
from sqlalchemy.engine import URL

# app.main은 import 시점에 설정을 읽어 앱을 만든다. 개발자의 backend/.env나 셸 환경과
# 무관하게 테스트가 돌도록 import 전에 테스트용 값을 넣는다(환경변수가 .env보다 우선한다).
os.environ["SUPABASE_JWT_SECRET"] = "test-jwt-secret-at-least-32-bytes-long!!"

from tests.postgres import (  # noqa: E402
    find_pg_bin,
    server_url_from_env,
    temporary_cluster,
    wait_until_ready,
)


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
