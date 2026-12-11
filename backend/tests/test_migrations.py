"""Alembic 마이그레이션을 실제 Postgres의 빈 database에 적용하고 되돌린다."""

import uuid

import psycopg
import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine
from sqlalchemy.engine import URL

from app.models import Base
from tests.postgres import APP_TABLES, downgrade, fresh_database, libpq_dsn, upgrade


def public_tables(db_url: URL) -> set[str]:
    with psycopg.connect(libpq_dsn(db_url)) as conn:
        rows = conn.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
        ).fetchall()
    return {row[0] for row in rows} - {"alembic_version"}


def constraint_exists(db_url: URL, name: str) -> bool:
    with psycopg.connect(libpq_dsn(db_url)) as conn:
        row = conn.execute("SELECT 1 FROM pg_constraint WHERE conname = %s", (name,)).fetchone()
    return row is not None


def test_upgrade_head_and_downgrade_base_on_empty_database(pg_server: URL) -> None:
    with fresh_database(pg_server) as db_url:
        assert public_tables(db_url) == set()

        upgrade(db_url)
        assert public_tables(db_url) == APP_TABLES
        # auth.users가 없는 일반 Postgres에서는 auth.users FK를 걸지 않는다.
        assert not constraint_exists(db_url, "users_id_auth_users_fkey")

        downgrade(db_url)
        assert public_tables(db_url) == set()

        # 되돌린 뒤 다시 올려도 된다.
        upgrade(db_url)
        assert public_tables(db_url) == APP_TABLES


def test_table_migration_runs_without_any_supabase_objects(pg_server: URL) -> None:
    # 0001(테이블)은 auth 스키마·역할이 전혀 없는 Postgres에서도 돈다.
    # 0002(RLS)는 Supabase의 auth.uid()와 authenticated 역할을 전제로 한다.
    with fresh_database(pg_server, supabase_auth=False) as db_url:
        upgrade(db_url, "0001")
        assert public_tables(db_url) == APP_TABLES
        downgrade(db_url)
        assert public_tables(db_url) == set()


def test_users_reference_auth_users_when_present(pg_server: URL) -> None:
    with fresh_database(pg_server, auth_users=True) as db_url:
        upgrade(db_url)
        assert constraint_exists(db_url, "users_id_auth_users_fkey")

        user_id = uuid.uuid4()
        with psycopg.connect(libpq_dsn(db_url), autocommit=True) as conn:
            with pytest.raises(psycopg.errors.ForeignKeyViolation):
                conn.execute(
                    "INSERT INTO users (id, email) VALUES (%s, 'a@example.com')", (user_id,)
                )
            conn.execute("INSERT INTO auth.users (id) VALUES (%s)", (user_id,))
            conn.execute("INSERT INTO users (id, email) VALUES (%s, 'a@example.com')", (user_id,))
            conn.execute(
                "INSERT INTO documents (user_id, title, document_type) VALUES (%s, 't', 'PDF')",
                (user_id,),
            )
            # Supabase에서 계정을 지우면 앱 사용자와 문서도 함께 지워진다.
            conn.execute("DELETE FROM auth.users WHERE id = %s", (user_id,))
            assert conn.execute("SELECT count(*) FROM users").fetchone() == (0,)
            assert conn.execute("SELECT count(*) FROM documents").fetchone() == (0,)

        downgrade(db_url)
        assert public_tables(db_url) == set()


def test_models_match_migrations(pg_server: URL) -> None:
    with fresh_database(pg_server) as db_url:
        upgrade(db_url)
        engine = create_engine(db_url)
        try:
            with engine.connect() as conn:
                diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
        finally:
            engine.dispose()
        assert diff == []


def test_lookup_indexes_exist(pg_server: URL) -> None:
    expected = {
        "ix_documents_user_id",
        "ix_document_contents_document_id",
        "uq_document_segments_order",
        "ix_translations_user_id",
        "ix_translations_document_id",
        "uq_vocabulary_user_term",
        "ix_vocabulary_user_id_next_review_at",
        "ix_vocabulary_contexts_vocabulary_id",
        "ix_vocabulary_contexts_document_id",
        "ix_vocabulary_reviews_vocabulary_id_reviewed_at",
        "ix_annotations_document_id",
        "ix_reading_sessions_user_id",
        "ix_reading_sessions_document_id",
    }
    with fresh_database(pg_server) as db_url:
        upgrade(db_url)
        with psycopg.connect(libpq_dsn(db_url)) as conn:
            rows = conn.execute("SELECT indexname FROM pg_indexes WHERE schemaname = 'public'")
            assert expected <= {row[0] for row in rows}


@pytest.mark.parametrize(
    ("sql", "constraint"),
    [
        (
            "INSERT INTO documents (user_id, title, document_type, status) "
            "VALUES (%(user)s, 't', 'PDF', 'DONE')",
            "ck_documents_status",
        ),
        (
            "INSERT INTO documents (user_id, title, document_type) VALUES (%(user)s, 't', 'EPUB')",
            "ck_documents_document_type",
        ),
        (
            "INSERT INTO vocabulary (user_id, term, status) VALUES (%(user)s, 'w', 'KNOWN')",
            "ck_vocabulary_status",
        ),
        (
            "INSERT INTO vocabulary_reviews (vocabulary_id, rating, next_review_at, interval_days) "
            "VALUES (%(vocab)s, 'PERFECT', now(), 1)",
            "ck_vocabulary_reviews_rating",
        ),
        (
            "INSERT INTO annotations (document_id, annotation_type) VALUES (%(doc)s, 'BOOKMARK')",
            "ck_annotations_annotation_type",
        ),
    ],
)
def test_check_constraints_reject_unknown_values(pg_server: URL, sql: str, constraint: str) -> None:
    with fresh_database(pg_server) as db_url:
        upgrade(db_url)
        with psycopg.connect(libpq_dsn(db_url), autocommit=True) as conn:
            user = conn.execute(
                "INSERT INTO users (id, email) VALUES (gen_random_uuid(), 'a@example.com') "
                "RETURNING id"
            ).fetchone()[0]
            doc = conn.execute(
                "INSERT INTO documents (user_id, title, document_type) "
                "VALUES (%s, 't', 'PDF') RETURNING id",
                (user,),
            ).fetchone()[0]
            vocab = conn.execute(
                "INSERT INTO vocabulary (user_id, term) VALUES (%s, 'w') RETURNING id", (user,)
            ).fetchone()[0]
            with pytest.raises(psycopg.errors.CheckViolation) as excinfo:
                conn.execute(sql, {"user": user, "doc": doc, "vocab": vocab})
            assert excinfo.value.diag.constraint_name == constraint
