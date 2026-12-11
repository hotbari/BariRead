"""일반 Postgres에 Supabase 대체물을 만든다(bootstrap_local_postgres.sql).

마이그레이션 0002(RLS)는 Supabase의 auth.uid()와 anon·authenticated 역할을 전제로 한다.
Supabase가 아닌 Postgres에서 `alembic upgrade head` 전에 한 번 실행한다.

    uv run python scripts/bootstrap_local_postgres.py

접속 대상은 앱 설정의 DATABASE_URL이다.
"""

import sys
from pathlib import Path

import psycopg
from sqlalchemy.engine import make_url

SQL_FILE = Path(__file__).with_name("bootstrap_local_postgres.sql")


def main() -> None:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from app.config import get_settings

    url = make_url(get_settings().database_url).set(drivername="postgresql")
    with psycopg.connect(url.render_as_string(hide_password=False), autocommit=True) as conn:
        conn.execute(SQL_FILE.read_text(encoding="utf-8"))
    print(f"bootstrap 완료: {url.render_as_string(hide_password=True)}")


if __name__ == "__main__":
    main()
