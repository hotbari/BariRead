"""RLS 정책을 실제 Postgres에서 검증한다.

Supabase가 PostgREST 요청마다 하는 것처럼 트랜잭션 안에서 authenticated 역할로 바꾸고
request.jwt.claims에 JWT 클레임을 넣은 뒤 쿼리한다.
"""

import json
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass

import psycopg
import pytest
from sqlalchemy.engine import URL

from tests.postgres import APP_TABLES, fresh_database, libpq_dsn, upgrade

USER_A = uuid.UUID("00000000-0000-0000-0000-00000000000a")
USER_B = uuid.UUID("00000000-0000-0000-0000-00000000000b")


@dataclass
class Seed:
    dsn: str
    doc_a: uuid.UUID
    doc_b: uuid.UUID
    vocab_a: uuid.UUID
    vocab_b: uuid.UUID
    segment_b: uuid.UUID


@pytest.fixture(scope="module")
def seeded(pg_server: URL) -> Iterator[Seed]:
    with fresh_database(pg_server) as db_url:
        upgrade(db_url)
        dsn = libpq_dsn(db_url)
        with psycopg.connect(dsn, autocommit=True) as conn:
            # Supabase가 public 스키마 테이블에 기본으로 주는 권한과 같다. 행 접근은 RLS가 가른다.
            conn.execute(
                "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public "
                "TO anon, authenticated"
            )
            conn.execute(
                "INSERT INTO users (id, email) VALUES (%s, 'a@example.com'), (%s, 'b@example.com')",
                (USER_A, USER_B),
            )
            ids = {}
            for owner, key in ((USER_A, "a"), (USER_B, "b")):
                ids[f"doc_{key}"] = conn.execute(
                    "INSERT INTO documents (user_id, title, document_type) "
                    "VALUES (%s, %s, 'PDF') RETURNING id",
                    (owner, f"doc {key}"),
                ).fetchone()[0]
                ids[f"vocab_{key}"] = conn.execute(
                    "INSERT INTO vocabulary (user_id, term) VALUES (%s, %s) RETURNING id",
                    (owner, f"word-{key}"),
                ).fetchone()[0]
                segment = conn.execute(
                    "INSERT INTO document_segments (document_id, segment_index, original_text) "
                    "VALUES (%s, 0, 'text') RETURNING id",
                    (ids[f"doc_{key}"],),
                ).fetchone()[0]
                ids[f"segment_{key}"] = segment
                conn.execute(
                    "INSERT INTO vocabulary_reviews "
                    "(vocabulary_id, rating, next_review_at, interval_days) "
                    "VALUES (%s, 'GOOD', now() + interval '1 day', 1)",
                    (ids[f"vocab_{key}"],),
                )
                conn.execute(
                    "INSERT INTO annotations (document_id, annotation_type, note) "
                    "VALUES (%s, 'NOTE', 'memo')",
                    (ids[f"doc_{key}"],),
                )
        yield Seed(
            dsn=dsn,
            doc_a=ids["doc_a"],
            doc_b=ids["doc_b"],
            vocab_a=ids["vocab_a"],
            vocab_b=ids["vocab_b"],
            segment_b=ids["segment_b"],
        )


@contextmanager
def as_user(dsn: str, user_id: uuid.UUID | None) -> Iterator[psycopg.Connection]:
    """authenticated 역할 + JWT 클레임으로 한 트랜잭션을 연다. 끝나면 롤백한다."""
    with psycopg.connect(dsn) as conn:
        conn.execute("SET LOCAL ROLE authenticated")
        claims = {"role": "authenticated"} | ({"sub": str(user_id)} if user_id else {})
        conn.execute("SELECT set_config('request.jwt.claims', %s, true)", (json.dumps(claims),))
        try:
            yield conn
        finally:
            conn.rollback()


def ids(conn: psycopg.Connection, sql: str, params: tuple = ()) -> set[uuid.UUID]:
    return {row[0] for row in conn.execute(sql, params).fetchall()}


def test_rls_enabled_with_policy_on_every_user_owned_table(seeded: Seed) -> None:
    with psycopg.connect(seeded.dsn) as conn:
        rows = conn.execute(
            "SELECT c.relname, c.relrowsecurity, count(p.polname) "
            "FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
            "LEFT JOIN pg_policy p ON p.polrelid = c.oid "
            "WHERE n.nspname = 'public' AND c.relkind = 'r' AND c.relname <> 'alembic_version' "
            "GROUP BY c.relname, c.relrowsecurity"
        ).fetchall()
    assert {name for name, _, _ in rows} == APP_TABLES
    for name, rls_enabled, policy_count in rows:
        assert rls_enabled, name
        assert policy_count >= 1, name


def test_user_sees_only_own_documents_and_vocabulary(seeded: Seed) -> None:
    with as_user(seeded.dsn, USER_A) as conn:
        assert ids(conn, "SELECT id FROM documents") == {seeded.doc_a}
        assert ids(conn, "SELECT id FROM vocabulary") == {seeded.vocab_a}
        assert ids(conn, "SELECT id FROM documents WHERE id = %s", (seeded.doc_b,)) == set()
        assert ids(conn, "SELECT id FROM vocabulary WHERE id = %s", (seeded.vocab_b,)) == set()
        assert ids(conn, "SELECT id FROM users") == {USER_A}
    with as_user(seeded.dsn, USER_B) as conn:
        assert ids(conn, "SELECT id FROM documents") == {seeded.doc_b}
        assert ids(conn, "SELECT id FROM vocabulary") == {seeded.vocab_b}


def test_user_cannot_see_child_rows_of_other_users(seeded: Seed) -> None:
    with as_user(seeded.dsn, USER_A) as conn:
        assert ids(conn, "SELECT document_id FROM document_segments") == {seeded.doc_a}
        assert ids(conn, "SELECT document_id FROM annotations") == {seeded.doc_a}
        assert ids(conn, "SELECT vocabulary_id FROM vocabulary_reviews") == {seeded.vocab_a}


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE documents SET title = 'hacked' WHERE id = %(doc_b)s",
        "DELETE FROM documents WHERE id = %(doc_b)s",
        "UPDATE vocabulary SET definition = 'hacked' WHERE id = %(vocab_b)s",
        "DELETE FROM vocabulary WHERE id = %(vocab_b)s",
    ],
)
def test_user_cannot_modify_other_users_rows(seeded: Seed, sql: str) -> None:
    params = {"doc_b": seeded.doc_b, "vocab_b": seeded.vocab_b}
    with as_user(seeded.dsn, USER_A) as conn:
        assert conn.execute(sql, params).rowcount == 0
    with psycopg.connect(seeded.dsn) as conn:
        assert conn.execute(
            "SELECT title FROM documents WHERE id = %s", (seeded.doc_b,)
        ).fetchone() == ("doc b",)
        assert conn.execute(
            "SELECT definition FROM vocabulary WHERE id = %s", (seeded.vocab_b,)
        ).fetchone() == (None,)


@pytest.mark.parametrize(
    "sql",
    [
        pytest.param(
            "INSERT INTO documents (user_id, title, document_type) VALUES (%(user_b)s, 'x', 'PDF')",
            id="document-for-other-user",
        ),
        pytest.param(
            "INSERT INTO vocabulary (user_id, term) VALUES (%(user_b)s, 'x')",
            id="vocabulary-for-other-user",
        ),
        pytest.param(
            "UPDATE documents SET user_id = %(user_b)s WHERE id = %(doc_a)s",
            id="hand-document-to-other-user",
        ),
        pytest.param(
            "UPDATE vocabulary SET user_id = %(user_b)s WHERE id = %(vocab_a)s",
            id="hand-vocabulary-to-other-user",
        ),
        pytest.param(
            "INSERT INTO document_segments (document_id, segment_index, original_text) "
            "VALUES (%(doc_b)s, 99, 'x')",
            id="segment-on-other-users-document",
        ),
        pytest.param(
            "INSERT INTO annotations (document_id, annotation_type) VALUES (%(doc_b)s, 'NOTE')",
            id="annotation-on-other-users-document",
        ),
        pytest.param(
            "INSERT INTO vocabulary_reviews (vocabulary_id, rating, next_review_at, interval_days) "
            "VALUES (%(vocab_b)s, 'EASY', now(), 1)",
            id="review-on-other-users-vocabulary",
        ),
        pytest.param(
            "INSERT INTO vocabulary_contexts (vocabulary_id, document_id, original_sentence) "
            "VALUES (%(vocab_a)s, %(doc_b)s, 'x')",
            id="own-vocabulary-context-on-other-users-document",
        ),
        pytest.param(
            "INSERT INTO reading_sessions (user_id, document_id) VALUES (%(user_a)s, %(doc_b)s)",
            id="own-reading-session-on-other-users-document",
        ),
        pytest.param(
            "INSERT INTO translations (user_id, document_id, source_text, translated_text, "
            "source_language, target_language) "
            "VALUES (%(user_a)s, %(doc_b)s, 'x', 'y', 'en', 'ko')",
            id="own-translation-on-other-users-document",
        ),
    ],
)
def test_user_cannot_write_rows_owned_by_other_users(seeded: Seed, sql: str) -> None:
    params = {
        "user_a": USER_A,
        "user_b": USER_B,
        "doc_a": seeded.doc_a,
        "doc_b": seeded.doc_b,
        "vocab_a": seeded.vocab_a,
        "vocab_b": seeded.vocab_b,
    }
    with as_user(seeded.dsn, USER_A) as conn:
        with pytest.raises(psycopg.errors.InsufficientPrivilege, match="row-level security"):
            conn.execute(sql, params)


def test_user_can_write_own_rows(seeded: Seed) -> None:
    with as_user(seeded.dsn, USER_A) as conn:
        doc = conn.execute(
            "INSERT INTO documents (user_id, title, document_type) "
            "VALUES (%s, 'mine', 'WEB') RETURNING id",
            (USER_A,),
        ).fetchone()[0]
        conn.execute(
            "INSERT INTO vocabulary_contexts (vocabulary_id, document_id, original_sentence) "
            "VALUES (%s, %s, 'sentence')",
            (seeded.vocab_a, doc),
        )
        conn.execute(
            "INSERT INTO reading_sessions (user_id, document_id) VALUES (%s, %s)", (USER_A, doc)
        )
        assert (
            conn.execute(
                "UPDATE vocabulary SET status = 'LEARNING' WHERE id = %s", (seeded.vocab_a,)
            ).rowcount
            == 1
        )


def test_request_without_user_claim_sees_nothing(seeded: Seed) -> None:
    with as_user(seeded.dsn, None) as conn:
        assert ids(conn, "SELECT id FROM documents") == set()
        assert ids(conn, "SELECT id FROM vocabulary") == set()
