"""Alembic 마이그레이션을 실제 Postgres의 빈 database에 적용하고 되돌린다."""

import os
import subprocess
import sys
import uuid
from datetime import timedelta

import psycopg
import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine
from sqlalchemy.engine import URL

from app.models import Base
from tests.postgres import (
    APP_TABLES,
    BACKEND_DIR,
    INITIAL_TABLES,
    downgrade,
    fresh_database,
    libpq_dsn,
    upgrade,
)


def public_tables(db_url: URL) -> set[str]:
    with psycopg.connect(libpq_dsn(db_url)) as conn:
        rows = conn.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
        ).fetchall()
    return {row[0] for row in rows} - {"alembic_version"}


def rls_tables(db_url: URL) -> set[str]:
    with psycopg.connect(libpq_dsn(db_url)) as conn:
        rows = conn.execute(
            "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE n.nspname = 'public' AND c.relkind = 'r' AND c.relrowsecurity"
        ).fetchall()
    return {row[0] for row in rows} - {"alembic_version"}


def constraint_exists(db_url: URL, name: str) -> bool:
    with psycopg.connect(libpq_dsn(db_url)) as conn:
        row = conn.execute("SELECT 1 FROM pg_constraint WHERE conname = %s", (name,)).fetchone()
    return row is not None


def run_in_backend(db_url: URL, *args: str) -> subprocess.CompletedProcess[str]:
    """README 절차의 명령을 backend/에서 DATABASE_URL만 바꿔 실행한다."""
    env = os.environ | {"DATABASE_URL": libpq_dsn(db_url)}
    return subprocess.run(
        [sys.executable, *args], cwd=BACKEND_DIR, env=env, capture_output=True, text=True
    )


def test_readme_procedure_on_empty_postgres(pg_server: URL) -> None:
    # Supabase 객체가 전혀 없는 빈 database에서 README의 명령을 그대로 실행한다.
    with fresh_database(pg_server, bootstrap=False) as db_url:
        assert public_tables(db_url) == set()

        for args in (
            ("scripts/bootstrap_local_postgres.py",),
            ("-m", "alembic", "upgrade", "head"),
        ):
            result = run_in_backend(db_url, *args)
            assert result.returncode == 0, result.stderr
        assert public_tables(db_url) == APP_TABLES
        assert rls_tables(db_url) == APP_TABLES
        # auth.users가 없는 일반 Postgres에서는 auth.users FK를 걸지 않는다.
        assert not constraint_exists(db_url, "users_id_auth_users_fkey")

        result = run_in_backend(db_url, "-m", "alembic", "downgrade", "base")
        assert result.returncode == 0, result.stderr
        assert public_tables(db_url) == set()

        # 되돌린 뒤 다시 올려도 된다.
        result = run_in_backend(db_url, "-m", "alembic", "upgrade", "head")
        assert result.returncode == 0, result.stderr
        assert public_tables(db_url) == APP_TABLES


def test_bootstrap_is_idempotent(pg_server: URL) -> None:
    with fresh_database(pg_server) as db_url:
        result = run_in_backend(db_url, "scripts/bootstrap_local_postgres.py")
        assert result.returncode == 0, result.stderr
        upgrade(db_url)
        downgrade(db_url)
        upgrade(db_url)
        assert rls_tables(db_url) == APP_TABLES


def test_upgrade_head_without_supabase_objects_fails_with_hint(pg_server: URL) -> None:
    # 0002는 auth.uid()를 만들지 않는다. 없으면 부트스트랩 방법을 알려 주며 멈추고,
    # 한 트랜잭션으로 돌기 때문에 0001도 남지 않는다.
    with fresh_database(pg_server, bootstrap=False) as db_url:
        result = run_in_backend(db_url, "-m", "alembic", "upgrade", "head")
        assert result.returncode != 0
        assert "bootstrap_local_postgres.py" in result.stderr
        assert public_tables(db_url) == set()


def test_table_migration_runs_without_any_supabase_objects(pg_server: URL) -> None:
    # 0001(테이블)은 auth 스키마·역할이 전혀 없는 Postgres에서도 돈다.
    with fresh_database(pg_server, bootstrap=False) as db_url:
        upgrade(db_url, "0001")
        assert public_tables(db_url) == INITIAL_TABLES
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


def test_vocabulary_migration_fills_existing_rows_and_reverts(pg_server: URL) -> None:
    # 0007: 기존 단어의 중복 판단 키와 첫 복습일을 채우고, 되돌리면 0006의 제약으로 돌아간다.
    with fresh_database(pg_server) as db_url:
        upgrade(db_url, "0006")
        with psycopg.connect(libpq_dsn(db_url), autocommit=True) as conn:
            user = conn.execute(
                "INSERT INTO users (id, email) VALUES (gen_random_uuid(), 'a@example.com') "
                "RETURNING id"
            ).fetchone()[0]
            conn.execute(
                "INSERT INTO vocabulary (user_id, term, lemma, created_at) "
                "VALUES (%s, 'Swollen', ' Swell ', '2026-12-01T00:00:00Z'), "
                "(%s, 'Rivers', NULL, '2026-12-01T00:00:00Z')",
                (user, user),
            )
        upgrade(db_url)
        with psycopg.connect(libpq_dsn(db_url)) as conn:
            rows = conn.execute(
                "SELECT term, normalized_lemma, next_review_at - created_at, review_step, status "
                "FROM vocabulary ORDER BY term"
            ).fetchall()
        day = timedelta(days=1)
        assert rows == [("Rivers", "rivers", day, 0, "NEW"), ("Swollen", "swell", day, 0, "NEW")]
        assert constraint_exists(db_url, "uq_vocabulary_user_normalized_lemma")
        assert not constraint_exists(db_url, "uq_vocabulary_user_term")

        downgrade(db_url, "0006")
        assert constraint_exists(db_url, "uq_vocabulary_user_term")
        assert not constraint_exists(db_url, "uq_vocabulary_user_normalized_lemma")
        assert not constraint_exists(db_url, "uq_vocabulary_contexts_position")


def test_annotation_migration_adds_position_and_color_check_and_reverts(pg_server: URL) -> None:
    # 0008: 위치 컬럼과 색상 CHECK를 더하고, 되돌리면 0007의 annotations로 돌아간다.
    def annotation_columns(db_url: URL) -> set[str]:
        with psycopg.connect(libpq_dsn(db_url)) as conn:
            rows = conn.execute(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema = 'public' AND table_name = 'annotations'"
            ).fetchall()
        return {row[0] for row in rows}

    with fresh_database(pg_server) as db_url:
        upgrade(db_url, "0007")
        assert not {"start_offset", "end_offset"} & annotation_columns(db_url)
        upgrade(db_url)
        assert {"start_offset", "end_offset"} <= annotation_columns(db_url)
        assert constraint_exists(db_url, "ck_annotations_color")

        downgrade(db_url, "0007")
        assert not {"start_offset", "end_offset"} & annotation_columns(db_url)
        assert not constraint_exists(db_url, "ck_annotations_color")
        upgrade(db_url)
        assert constraint_exists(db_url, "ck_annotations_color")


def test_ai_cache_vocabulary_migration_keeps_document_cache_and_reverts(pg_server: URL) -> None:
    # 0009: 문서 캐시는 그대로 두고 단어 캐시를 받을 수 있게 하며, 되돌리면 단어 캐시만 지우고
    # 0008의 ai_cache(document_id NOT NULL, vocabulary_id 없음)로 돌아간다.
    def ai_cache_columns(db_url: URL) -> dict[str, str]:
        with psycopg.connect(libpq_dsn(db_url)) as conn:
            rows = conn.execute(
                "SELECT column_name, is_nullable FROM information_schema.columns "
                "WHERE table_schema = 'public' AND table_name = 'ai_cache'"
            ).fetchall()
        return dict(rows)

    insert = (
        "INSERT INTO ai_cache (user_id, document_id, kind, cache_key, model, prompt_version, "
        "result) VALUES (%s, %s, 'word_analysis', %s, 'm', 'v', '{}')"
    )
    with fresh_database(pg_server) as db_url:
        upgrade(db_url, "0008")
        assert ai_cache_columns(db_url)["document_id"] == "NO"
        assert "vocabulary_id" not in ai_cache_columns(db_url)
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
            conn.execute(insert, (user, doc, "before"))

        upgrade(db_url)
        assert ai_cache_columns(db_url)["document_id"] == "YES"
        assert constraint_exists(db_url, "ck_ai_cache_one_source")
        with psycopg.connect(libpq_dsn(db_url), autocommit=True) as conn:
            vocab = conn.execute(
                "INSERT INTO vocabulary (user_id, term, normalized_lemma, next_review_at) "
                "VALUES (%s, 'w', 'w', now()) RETURNING id",
                (user,),
            ).fetchone()[0]
            conn.execute(
                "INSERT INTO ai_cache (user_id, vocabulary_id, kind, cache_key, model, "
                "prompt_version, result) "
                "VALUES (%s, %s, 'personalized_examples', 'word', 'm', 'v', '{}')",
                (user, vocab),
            )
            # 단어를 지우면 그 단어의 캐시도 지워진다.
            conn.execute("DELETE FROM vocabulary WHERE id = %s", (vocab,))
            assert conn.execute("SELECT cache_key FROM ai_cache").fetchall() == [("before",)]
            vocab = conn.execute(
                "INSERT INTO vocabulary (user_id, term, normalized_lemma, next_review_at) "
                "VALUES (%s, 'w', 'w', now()) RETURNING id",
                (user,),
            ).fetchone()[0]
            conn.execute(
                "INSERT INTO ai_cache (user_id, vocabulary_id, kind, cache_key, model, "
                "prompt_version, result) "
                "VALUES (%s, %s, 'personalized_examples', 'word', 'm', 'v', '{}')",
                (user, vocab),
            )

        downgrade(db_url, "0008")
        assert ai_cache_columns(db_url)["document_id"] == "NO"
        assert "vocabulary_id" not in ai_cache_columns(db_url)
        assert not constraint_exists(db_url, "ck_ai_cache_one_source")
        with psycopg.connect(libpq_dsn(db_url)) as conn:
            assert conn.execute("SELECT cache_key FROM ai_cache").fetchall() == [("before",)]
        upgrade(db_url)
        assert constraint_exists(db_url, "ck_ai_cache_one_source")


def test_lookup_indexes_exist(pg_server: URL) -> None:
    expected = {
        "ix_documents_user_id",
        "uq_documents_user_content_hash",
        "uq_documents_user_source_url",
        "ix_document_contents_document_id",
        "uq_document_segments_order",
        "ix_translations_user_id",
        "ix_translations_document_id",
        "ix_translations_segment_id",
        "uq_vocabulary_user_normalized_lemma",
        "ix_vocabulary_user_id_next_review_at",
        "ix_vocabulary_contexts_vocabulary_id",
        "ix_vocabulary_contexts_document_id",
        "ix_vocabulary_contexts_segment_id",
        "ix_vocabulary_reviews_vocabulary_id_reviewed_at",
        "uq_vocabulary_contexts_position",
        "ix_annotations_document_id",
        "ix_annotations_segment_id",
        "ix_reading_sessions_user_id",
        "ix_reading_sessions_document_id",
        "ix_ai_usage_user_id_created_at",
        "uq_ai_cache_user_key",
        "ix_ai_cache_document_id",
        "ix_ai_cache_vocabulary_id",
        "uq_translations_user_cache_key",
        "uq_full_translation_jobs_document",
        "ix_full_translation_jobs_user_id",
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
            "INSERT INTO vocabulary (user_id, term, normalized_lemma, next_review_at, status) "
            "VALUES (%(user)s, 'w', 'w', now(), 'KNOWN')",
            "ck_vocabulary_status",
        ),
        (
            "UPDATE vocabulary SET review_step = -1 WHERE id = %(vocab)s",
            "ck_vocabulary_review_step",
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
        (
            "INSERT INTO annotations (document_id, annotation_type, color) "
            "VALUES (%(doc)s, 'HIGHLIGHT', 'yellow')",
            "ck_annotations_color",
        ),
        (
            "INSERT INTO ai_usage (user_id, kind, model, input_tokens, cache_hit) "
            "VALUES (%(user)s, 'word_analysis', 'm', -1, false)",
            "ck_ai_usage_tokens",
        ),
        (
            "INSERT INTO ai_cache (user_id, kind, cache_key, model, prompt_version, result) "
            "VALUES (%(user)s, 'word_analysis', 'k', 'm', 'v', '{}')",
            "ck_ai_cache_one_source",
        ),
        (
            "INSERT INTO ai_cache (user_id, document_id, vocabulary_id, kind, cache_key, model, "
            "prompt_version, result) "
            "VALUES (%(user)s, %(doc)s, %(vocab)s, 'word_analysis', 'k', 'm', 'v', '{}')",
            "ck_ai_cache_one_source",
        ),
        (
            "INSERT INTO document_segments (document_id, segment_index, original_text, "
            "translation_status) VALUES (%(doc)s, 0, 't', 'SKIPPED')",
            "ck_document_segments_translation_status",
        ),
        (
            "INSERT INTO full_translation_jobs (user_id, document_id, target_language, status) "
            "VALUES (%(user)s, %(doc)s, 'ko', 'DONE')",
            "ck_full_translation_jobs_status",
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
                "INSERT INTO vocabulary (user_id, term, normalized_lemma, next_review_at) "
                "VALUES (%s, 'w', 'w', now()) RETURNING id",
                (user,),
            ).fetchone()[0]
            with pytest.raises(psycopg.errors.CheckViolation) as excinfo:
                conn.execute(sql, {"user": user, "doc": doc, "vocab": vocab})
            assert excinfo.value.diag.constraint_name == constraint
