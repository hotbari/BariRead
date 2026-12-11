"""테스트용 실제 Postgres 준비.

- TEST_DATABASE_URL이 있으면 그 서버를 쓴다(CREATEDB 권한 필요).
- 없으면 initdb/pg_ctl로 임시 디렉터리에 클러스터를 띄운다. 바이너리는 PG_BIN,
  PATH의 initdb, `pg_config --bindir` 순으로 찾는다.

어느 쪽이든 테스트마다 새 database를 만들고 끝나면 지운다. 개발용 DATABASE_URL은 일부러 쓰지
않는다. 테스트가 downgrade base로 스키마를 지우기 때문이다.
"""

import os
import shutil
import socket
import subprocess
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import psycopg
from alembic import command
from alembic.config import Config
from sqlalchemy.engine import URL, make_url

BACKEND_DIR = Path(__file__).resolve().parent.parent

# PRD 5.2의 테이블
APP_TABLES = {
    "users",
    "user_preferences",
    "documents",
    "document_contents",
    "document_segments",
    "translations",
    "vocabulary",
    "vocabulary_contexts",
    "vocabulary_reviews",
    "annotations",
    "reading_sessions",
}

# Supabase가 제공하는 것 중 마이그레이션(정책)이 기대하는 부분만 흉내 낸다.
# auth.uid()는 Supabase 구현과 같이 request.jwt.claim.sub 또는 request.jwt.claims의 sub를 읽는다.
SUPABASE_ROLES_SQL = """
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'anon') THEN
        CREATE ROLE anon NOLOGIN;
    END IF;
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'authenticated') THEN
        CREATE ROLE authenticated NOLOGIN;
    END IF;
END
$$;
"""

SUPABASE_AUTH_SQL = """
CREATE SCHEMA auth;
GRANT USAGE ON SCHEMA auth TO anon, authenticated;
CREATE FUNCTION auth.uid() RETURNS uuid
LANGUAGE sql STABLE
AS $$
    SELECT coalesce(
        nullif(current_setting('request.jwt.claim.sub', true), ''),
        nullif(current_setting('request.jwt.claims', true), '')::jsonb ->> 'sub'
    )::uuid
$$;
"""

AUTH_USERS_SQL = "CREATE TABLE auth.users (id uuid PRIMARY KEY);"


def find_pg_bin() -> Path | None:
    if pg_bin := os.environ.get("PG_BIN"):
        return Path(pg_bin)
    if initdb := shutil.which("initdb"):
        return Path(initdb).parent
    if pg_config := shutil.which("pg_config"):
        result = subprocess.run([pg_config, "--bindir"], capture_output=True, text=True, check=True)
        return Path(result.stdout.strip())
    return None


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@contextmanager
def temporary_cluster(pg_bin: Path, base_dir: Path) -> Iterator[URL]:
    data_dir = base_dir / "data"
    log_file = base_dir / "postgres.log"
    port = _free_port()
    subprocess.run(
        [
            str(pg_bin / "initdb"),
            "-D", str(data_dir),
            "-U", "postgres",
            "-A", "trust",
            "-E", "UTF8",
            "--locale=C",
        ],
        check=True,
        capture_output=True,
    )  # fmt: skip
    # 포트와 접속 방식은 postgresql.conf에 적는다. pg_ctl -o의 셸 인용이 OS마다 다르기 때문이다.
    # 유닉스 소켓은 끄고 TCP만 쓴다(macOS 소켓 경로 길이 제한, Windows 호환).
    with (data_dir / "postgresql.conf").open("a", encoding="utf-8") as conf:
        conf.write(
            f"\nport = {port}\n"
            "listen_addresses = '127.0.0.1'\n"
            "unix_socket_directories = ''\n"
            "fsync = off\n"
        )
    subprocess.run(
        [str(pg_bin / "pg_ctl"), "-D", str(data_dir), "-l", str(log_file), "-w", "start"],
        check=True,
        capture_output=True,
    )
    try:
        yield URL.create(
            "postgresql+psycopg",
            username="postgres",
            host="127.0.0.1",
            port=port,
            database="postgres",
        )
    finally:
        subprocess.run(
            [str(pg_bin / "pg_ctl"), "-D", str(data_dir), "-m", "immediate", "-w", "stop"],
            check=False,
            capture_output=True,
        )


def server_url_from_env() -> URL | None:
    raw = os.environ.get("TEST_DATABASE_URL")
    if not raw:
        return None
    return make_url(raw).set(drivername="postgresql+psycopg")


def libpq_dsn(url: URL) -> str:
    """psycopg.connect에 넘길 수 있는 postgresql:// 문자열."""
    return url.set(drivername="postgresql").render_as_string(hide_password=False)


@contextmanager
def fresh_database(
    server_url: URL, *, supabase_auth: bool = True, auth_users: bool = False
) -> Iterator[URL]:
    """서버에 빈 database를 만들고, 필요하면 Supabase 대체물을 깐 뒤 URL을 돌려준다."""
    name = f"bariread_test_{uuid.uuid4().hex[:12]}"
    admin_dsn = libpq_dsn(server_url)
    with psycopg.connect(admin_dsn, autocommit=True) as admin:
        admin.execute(f'CREATE DATABASE "{name}"')
    db_url = server_url.set(database=name)
    try:
        with psycopg.connect(libpq_dsn(db_url), autocommit=True) as conn:
            if supabase_auth:
                conn.execute(SUPABASE_ROLES_SQL)
                conn.execute(SUPABASE_AUTH_SQL)
                if auth_users:
                    conn.execute(AUTH_USERS_SQL)
        yield db_url
    finally:
        with psycopg.connect(admin_dsn, autocommit=True) as admin:
            admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


def alembic_config(db_url: URL) -> Config:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    # ini 보간 문법 때문에 %는 %%로 적어야 한다.
    config.set_main_option(
        "sqlalchemy.url", db_url.render_as_string(hide_password=False).replace("%", "%%")
    )
    config.attributes["configure_logger"] = False
    return config


def upgrade(db_url: URL, revision: str = "head") -> None:
    command.upgrade(alembic_config(db_url), revision)


def downgrade(db_url: URL, revision: str = "base") -> None:
    command.downgrade(alembic_config(db_url), revision)


def wait_until_ready(server_url: URL, timeout: float = 10.0) -> None:
    deadline = time.monotonic() + timeout
    while True:
        try:
            with psycopg.connect(libpq_dsn(server_url), connect_timeout=2):
                return
        except psycopg.OperationalError:
            if time.monotonic() > deadline:
                raise
            time.sleep(0.1)
