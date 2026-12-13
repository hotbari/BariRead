"""RLS 정책을 실제 Postgres에서 검증한다.

Supabase가 PostgREST 요청마다 하는 것처럼 트랜잭션 안에서 authenticated(또는 anon) 역할로
바꾸고 request.jwt.claims에 JWT 클레임을 넣은 뒤 쿼리한다. 테이블 권한은 Supabase 기본값과 같게
bootstrap SQL의 기본 권한(anon·authenticated에 모든 권한)으로 주어지고, 행 접근은 RLS가 가른다.
"""

import json
import uuid
from collections.abc import Iterator
from contextlib import contextmanager

import psycopg
import pytest
from sqlalchemy.engine import URL

from tests.postgres import AI_TABLES, APP_TABLES, fresh_database, libpq_dsn, upgrade

USER_A = uuid.UUID("00000000-0000-0000-0000-00000000000a")
USER_B = uuid.UUID("00000000-0000-0000-0000-00000000000b")

# 테이블별 기본키 열
PRIMARY_KEYS = {table: "id" for table in APP_TABLES} | {"user_preferences": "user_id"}

# 사용자마다 모든 테이블에 한 행씩 넣는다. 각 INSERT는 앞에서 만든 키(%(...)s)를 쓰고
# 새 행의 기본키를 돌려준다.
SEED_STATEMENTS = [
    ("users", "INSERT INTO users (id, email) VALUES (%(user)s, %(email)s) RETURNING id"),
    (
        "user_preferences",
        "INSERT INTO user_preferences (user_id) VALUES (%(user)s) RETURNING user_id",
    ),
    (
        "documents",
        "INSERT INTO documents (user_id, title, document_type) "
        "VALUES (%(user)s, %(title)s, 'PDF') RETURNING id",
    ),
    (
        "document_contents",
        "INSERT INTO document_contents (document_id, content) "
        "VALUES (%(documents)s, 'text') RETURNING id",
    ),
    (
        "document_segments",
        "INSERT INTO document_segments (document_id, segment_index, original_text) "
        "VALUES (%(documents)s, 0, 'text') RETURNING id",
    ),
    (
        "translations",
        "INSERT INTO translations (user_id, document_id, segment_id, source_text, "
        "translated_text, source_language, target_language) "
        "VALUES (%(user)s, %(documents)s, %(document_segments)s, 'x', 'y', 'en', 'ko') "
        "RETURNING id",
    ),
    (
        "vocabulary",
        "INSERT INTO vocabulary (user_id, term, normalized_lemma, next_review_at) "
        "VALUES (%(user)s, %(title)s, %(title)s, now()) RETURNING id",
    ),
    (
        "vocabulary_contexts",
        "INSERT INTO vocabulary_contexts (vocabulary_id, document_id, segment_id, "
        "original_sentence) VALUES (%(vocabulary)s, %(documents)s, %(document_segments)s, 's') "
        "RETURNING id",
    ),
    (
        "vocabulary_reviews",
        "INSERT INTO vocabulary_reviews (vocabulary_id, rating, next_review_at, interval_days) "
        "VALUES (%(vocabulary)s, 'GOOD', now() + interval '1 day', 1) RETURNING id",
    ),
    (
        "annotations",
        "INSERT INTO annotations (document_id, segment_id, annotation_type, note) "
        "VALUES (%(documents)s, %(document_segments)s, 'NOTE', 'memo') RETURNING id",
    ),
    (
        "reading_sessions",
        "INSERT INTO reading_sessions (user_id, document_id) "
        "VALUES (%(user)s, %(documents)s) RETURNING id",
    ),
    (
        "ai_usage",
        "INSERT INTO ai_usage (user_id, kind, model, input_tokens, output_tokens, cache_hit) "
        "VALUES (%(user)s, 'word_analysis', 'm', 10, 5, false) RETURNING id",
    ),
    (
        "ai_cache",
        "INSERT INTO ai_cache (user_id, document_id, kind, cache_key, model, prompt_version, "
        "result) VALUES (%(user)s, %(documents)s, 'word_analysis', %(title)s, 'm', 'v1', '{}') "
        "RETURNING id",
    ),
    (
        "full_translation_jobs",
        "INSERT INTO full_translation_jobs (user_id, document_id, target_language, status) "
        "VALUES (%(user)s, %(documents)s, 'ko', 'COMPLETED') RETURNING id",
    ),
]


class Seed:
    def __init__(self, dsn: str, rows: dict[str, dict[str, uuid.UUID]]) -> None:
        self.dsn = dsn
        # rows["a"]["documents"] -> 사용자 A의 문서 id
        self.rows = rows

    def params(self) -> dict[str, uuid.UUID]:
        return {
            f"{table}_{key}": value
            for key, tables in self.rows.items()
            for table, value in tables.items()
        } | {"user_a": USER_A, "user_b": USER_B}


@pytest.fixture(scope="module")
def seeded(pg_server: URL) -> Iterator[Seed]:
    with fresh_database(pg_server) as db_url:
        upgrade(db_url)
        dsn = libpq_dsn(db_url)
        rows: dict[str, dict[str, uuid.UUID]] = {}
        with psycopg.connect(dsn, autocommit=True) as conn:
            for key, user in (("a", USER_A), ("b", USER_B)):
                params: dict[str, object] = {
                    "user": user,
                    "email": f"{key}@example.com",
                    "title": f"title-{key}",
                }
                for table, sql in SEED_STATEMENTS:
                    params[table] = conn.execute(sql, params).fetchone()[0]
                rows[key] = {table: params[table] for table, _ in SEED_STATEMENTS}
        yield Seed(dsn, rows)


@contextmanager
def as_role(
    dsn: str, user_id: uuid.UUID | None, role: str = "authenticated"
) -> Iterator[psycopg.Connection]:
    """역할 + JWT 클레임으로 한 트랜잭션을 연다. 끝나면 롤백한다."""
    with psycopg.connect(dsn) as conn:
        conn.execute(f"SET LOCAL ROLE {role}")
        claims = {"role": role} | ({"sub": str(user_id)} if user_id else {})
        conn.execute("SELECT set_config('request.jwt.claims', %s, true)", (json.dumps(claims),))
        try:
            yield conn
        finally:
            conn.rollback()


def keys(conn: psycopg.Connection, table: str) -> set[uuid.UUID]:
    rows = conn.execute(f"SELECT {PRIMARY_KEYS[table]} FROM {table}").fetchall()
    return {row[0] for row in rows}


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


@pytest.mark.parametrize("table", sorted(APP_TABLES))
def test_user_reads_only_own_rows(seeded: Seed, table: str) -> None:
    for key, user in (("a", USER_A), ("b", USER_B)):
        with as_role(seeded.dsn, user) as conn:
            assert keys(conn, table) == {seeded.rows[key][table]}


# users와 AI 테이블은 클라이언트가 읽기만 한다(아래 별도 테스트).
@pytest.mark.parametrize("table", sorted(APP_TABLES - {"users"} - AI_TABLES))
def test_user_modifies_only_own_rows(seeded: Seed, table: str) -> None:
    pk = PRIMARY_KEYS[table]
    own, other = seeded.rows["a"][table], seeded.rows["b"][table]
    with as_role(seeded.dsn, USER_A) as conn:
        update = f"UPDATE {table} SET {pk} = {pk} WHERE {pk} = %s"
        assert conn.execute(update, (other,)).rowcount == 0
        assert conn.execute(f"DELETE FROM {table} WHERE {pk} = %s", (other,)).rowcount == 0
        # 같은 문장이 본인 행에는 적용되므로 위의 0행은 RLS 때문이다.
        assert conn.execute(update, (own,)).rowcount == 1
    with psycopg.connect(seeded.dsn) as conn:
        assert conn.execute(f"SELECT 1 FROM {table} WHERE {pk} = %s", (other,)).fetchone()


def test_users_table_is_read_only_for_clients(seeded: Seed) -> None:
    # users는 auth.users의 사본이라 클라이언트는 본인 행을 읽기만 한다.
    with as_role(seeded.dsn, USER_A) as conn:
        assert conn.execute("UPDATE users SET email = 'x@example.com'").rowcount == 0
        assert conn.execute("DELETE FROM users").rowcount == 0
    with as_role(seeded.dsn, USER_A) as conn:
        with pytest.raises(psycopg.errors.InsufficientPrivilege, match="row-level security"):
            conn.execute("INSERT INTO users (id, email) VALUES (%s, 'x@example.com')", (USER_A,))


AI_TABLE_INSERTS = {
    "ai_usage": "INSERT INTO ai_usage (user_id, kind, model, cache_hit) "
    "VALUES (%(user_a)s, 'word_analysis', 'm', false)",
    "ai_cache": "INSERT INTO ai_cache (user_id, document_id, kind, cache_key, model, "
    "prompt_version, result) "
    "VALUES (%(user_a)s, %(documents_a)s, 'word_analysis', 'k', 'm', 'v1', '{}')",
    "full_translation_jobs": "INSERT INTO full_translation_jobs "
    "(user_id, document_id, target_language, status) "
    "VALUES (%(user_a)s, %(documents_a)s, 'ja', 'RUNNING')",
}
# 테이블별로 클라이언트가 바꿔 보려는 열과 시드 값
AI_TABLE_COLUMNS = {
    "ai_usage": ("kind", "word_analysis"),
    "ai_cache": ("kind", "word_analysis"),
    "full_translation_jobs": ("status", "COMPLETED"),
}


@pytest.mark.parametrize("table", sorted(AI_TABLES))
def test_ai_tables_are_read_only_for_clients(seeded: Seed, table: str) -> None:
    # 사용량·캐시·전체 번역 작업은 서버만 쓴다. 본인 행이라도 지워 한도를 피하거나 캐시·진행
    # 상태를 바꾸지 못한다.
    own = seeded.rows["a"][table]
    column, value = AI_TABLE_COLUMNS[table]
    with as_role(seeded.dsn, USER_A) as conn:
        assert keys(conn, table) == {own}
        update = f"UPDATE {table} SET {column} = 'x' WHERE id = %s"
        assert conn.execute(update, (own,)).rowcount == 0
        assert conn.execute(f"DELETE FROM {table} WHERE id = %s", (own,)).rowcount == 0
    with as_role(seeded.dsn, USER_A) as conn:
        with pytest.raises(psycopg.errors.InsufficientPrivilege, match="row-level security"):
            conn.execute(AI_TABLE_INSERTS[table], seeded.params())
    with psycopg.connect(seeded.dsn) as conn:
        select = f"SELECT {column} FROM {table} WHERE id = %s"
        assert conn.execute(select, (own,)).fetchone() == (value,)


@pytest.mark.parametrize(("viewer", "visible"), [(USER_A, True), (USER_B, False)])
def test_vocabulary_cache_rows_follow_owner_policy(
    seeded: Seed, viewer: uuid.UUID, visible: bool
) -> None:
    # 0009: 단어에 묶인 캐시 행(document_id NULL, 개인별 예문)도 같은 user_id 정책을 따른다.
    with psycopg.connect(seeded.dsn) as conn:
        row = conn.execute(
            "INSERT INTO ai_cache (user_id, vocabulary_id, kind, cache_key, model, "
            "prompt_version, result) VALUES (%s, %s, 'personalized_examples', 'word', 'm', 'v1', "
            "'{}') RETURNING id",
            (USER_A, seeded.rows["a"]["vocabulary"]),
        ).fetchone()[0]
        conn.execute("SET LOCAL ROLE authenticated")
        claims = json.dumps({"role": "authenticated", "sub": str(viewer)})
        conn.execute("SELECT set_config('request.jwt.claims', %s, true)", (claims,))
        found = conn.execute("SELECT id FROM ai_cache WHERE id = %s", (row,)).fetchall()
        assert (found == [(row,)]) is visible
        conn.rollback()


@pytest.mark.parametrize(
    "sql",
    [
        pytest.param(
            "INSERT INTO documents (user_id, title, document_type) VALUES (%(user_b)s, 'x', 'PDF')",
            id="document-for-other-user",
        ),
        pytest.param(
            "INSERT INTO vocabulary (user_id, term, normalized_lemma, next_review_at) "
            "VALUES (%(user_b)s, 'x', 'x', now())",
            id="vocabulary-for-other-user",
        ),
        pytest.param(
            "INSERT INTO user_preferences (user_id) VALUES (%(user_b)s)",
            id="preferences-for-other-user",
        ),
        pytest.param(
            "UPDATE documents SET user_id = %(user_b)s WHERE id = %(documents_a)s",
            id="hand-document-to-other-user",
        ),
        pytest.param(
            "UPDATE vocabulary SET user_id = %(user_b)s WHERE id = %(vocabulary_a)s",
            id="hand-vocabulary-to-other-user",
        ),
        pytest.param(
            "INSERT INTO document_contents (document_id, content) VALUES (%(documents_b)s, 'x')",
            id="content-on-other-users-document",
        ),
        pytest.param(
            "INSERT INTO document_segments (document_id, segment_index, original_text) "
            "VALUES (%(documents_b)s, 99, 'x')",
            id="segment-on-other-users-document",
        ),
        pytest.param(
            "UPDATE document_segments SET document_id = %(documents_b)s "
            "WHERE id = %(document_segments_a)s",
            id="move-segment-to-other-users-document",
        ),
        pytest.param(
            "INSERT INTO annotations (document_id, annotation_type) "
            "VALUES (%(documents_b)s, 'NOTE')",
            id="annotation-on-other-users-document",
        ),
        pytest.param(
            "INSERT INTO vocabulary_reviews (vocabulary_id, rating, next_review_at, interval_days) "
            "VALUES (%(vocabulary_b)s, 'EASY', now(), 1)",
            id="review-on-other-users-vocabulary",
        ),
        pytest.param(
            "INSERT INTO vocabulary_contexts (vocabulary_id, document_id, original_sentence) "
            "VALUES (%(vocabulary_a)s, %(documents_b)s, 'x')",
            id="own-vocabulary-context-on-other-users-document",
        ),
        pytest.param(
            "INSERT INTO vocabulary_contexts (vocabulary_id, document_id, original_sentence) "
            "VALUES (%(vocabulary_b)s, %(documents_a)s, 'x')",
            id="vocabulary-context-on-other-users-vocabulary",
        ),
        pytest.param(
            "INSERT INTO reading_sessions (user_id, document_id) "
            "VALUES (%(user_a)s, %(documents_b)s)",
            id="own-reading-session-on-other-users-document",
        ),
        pytest.param(
            "INSERT INTO translations (user_id, document_id, source_text, translated_text, "
            "source_language, target_language) "
            "VALUES (%(user_a)s, %(documents_b)s, 'x', 'y', 'en', 'ko')",
            id="own-translation-on-other-users-document",
        ),
        # 본인 문서에 붙이더라도 다른 사용자의 세그먼트를 가리킬 수 없다.
        pytest.param(
            "INSERT INTO annotations (document_id, segment_id, annotation_type) "
            "VALUES (%(documents_a)s, %(document_segments_b)s, 'NOTE')",
            id="annotation-with-other-users-segment",
        ),
        pytest.param(
            "INSERT INTO translations (user_id, document_id, segment_id, source_text, "
            "translated_text, source_language, target_language) "
            "VALUES (%(user_a)s, %(documents_a)s, %(document_segments_b)s, 'x', 'y', 'en', 'ko')",
            id="translation-with-other-users-segment",
        ),
        pytest.param(
            "INSERT INTO vocabulary_contexts (vocabulary_id, document_id, segment_id, "
            "original_sentence) "
            "VALUES (%(vocabulary_a)s, %(documents_a)s, %(document_segments_b)s, 'x')",
            id="vocabulary-context-with-other-users-segment",
        ),
        pytest.param(
            "UPDATE annotations SET segment_id = %(document_segments_b)s "
            "WHERE id = %(annotations_a)s",
            id="point-annotation-at-other-users-segment",
        ),
        # 존재하지 않는 세그먼트도 FK 오류가 아니라 RLS 오류로 거부해 존재 여부를 드러내지 않는다.
        pytest.param(
            "INSERT INTO annotations (document_id, segment_id, annotation_type) "
            "VALUES (%(documents_a)s, '00000000-0000-0000-0000-0000000000ff', 'NOTE')",
            id="annotation-with-unknown-segment",
        ),
    ],
)
def test_user_cannot_write_rows_owned_by_other_users(seeded: Seed, sql: str) -> None:
    with as_role(seeded.dsn, USER_A) as conn:
        with pytest.raises(psycopg.errors.InsufficientPrivilege, match="row-level security"):
            conn.execute(sql, seeded.params())


def test_user_can_write_own_rows(seeded: Seed) -> None:
    own = seeded.rows["a"]
    with as_role(seeded.dsn, USER_A) as conn:
        doc = conn.execute(
            "INSERT INTO documents (user_id, title, document_type) "
            "VALUES (%s, 'mine', 'WEB') RETURNING id",
            (USER_A,),
        ).fetchone()[0]
        segment = conn.execute(
            "INSERT INTO document_segments (document_id, segment_index, original_text) "
            "VALUES (%s, 0, 'text') RETURNING id",
            (doc,),
        ).fetchone()[0]
        conn.execute(
            "INSERT INTO vocabulary_contexts (vocabulary_id, document_id, segment_id, "
            "original_sentence) VALUES (%s, %s, %s, 'sentence')",
            (own["vocabulary"], doc, segment),
        )
        conn.execute(
            "INSERT INTO annotations (document_id, segment_id, annotation_type) "
            "VALUES (%s, %s, 'HIGHLIGHT')",
            (doc, segment),
        )
        conn.execute(
            "INSERT INTO translations (user_id, document_id, segment_id, source_text, "
            "translated_text, source_language, target_language) "
            "VALUES (%s, %s, %s, 'x', 'y', 'en', 'ko')",
            (USER_A, doc, segment),
        )
        conn.execute(
            "INSERT INTO reading_sessions (user_id, document_id) VALUES (%s, %s)", (USER_A, doc)
        )


@pytest.mark.parametrize("table", sorted(APP_TABLES))
def test_request_without_user_claim_sees_nothing(seeded: Seed, table: str) -> None:
    with as_role(seeded.dsn, None) as conn:
        assert keys(conn, table) == set()


@pytest.mark.parametrize("table", sorted(APP_TABLES))
def test_anon_role_sees_nothing(seeded: Seed, table: str) -> None:
    # anon 키(로그인 전)로는 sub가 있어도 정책이 적용되지 않는다.
    with as_role(seeded.dsn, USER_A, role="anon") as conn:
        assert keys(conn, table) == set()


def test_anon_role_cannot_insert(seeded: Seed) -> None:
    with as_role(seeded.dsn, USER_A, role="anon") as conn:
        with pytest.raises(psycopg.errors.InsufficientPrivilege, match="row-level security"):
            conn.execute(
                "INSERT INTO documents (user_id, title, document_type) VALUES (%s, 'x', 'PDF')",
                (USER_A,),
            )


@pytest.mark.parametrize("role", ["anon", "authenticated"])
@pytest.mark.parametrize(
    "sql",
    ["SELECT version_num FROM alembic_version", "DELETE FROM alembic_version"],
)
def test_clients_cannot_touch_alembic_version(seeded: Seed, role: str, sql: str) -> None:
    with as_role(seeded.dsn, USER_A, role=role) as conn:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(sql)
    with psycopg.connect(seeded.dsn) as conn:
        assert conn.execute("SELECT version_num FROM alembic_version").fetchone() == ("0009",)
