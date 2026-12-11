"""enable row level security

사용자 소유 테이블마다 RLS를 켜고 Supabase auth.uid() 기준 정책을 둔다.

- 정책은 Supabase의 authenticated 역할에만 적용한다. anon 역할에는 정책이 없으므로 아무 행도
  보이지 않는다. service_role과 테이블 소유자(FastAPI가 쓰는 접속)는 RLS를 우회하므로
  API 계층도 항상 user_id로 거른다(backend/README.md).
- auth.uid()와 anon·authenticated 역할은 Supabase가 제공한다. 이 마이그레이션은 만들지 않고,
  없으면 에러로 멈춘다. 일반 Postgres에서는 먼저 scripts/bootstrap_local_postgres.py를 실행한다.
- (select auth.uid())로 감싸 행마다가 아니라 쿼리당 한 번만 평가되게 한다(Supabase 권장).
- user_id 열이 없는 테이블은 부모(documents, vocabulary)의 소유자를 EXISTS로 확인한다.
  documents를 가리키는 테이블은 쓰기(WITH CHECK)에서도 그 문서가 본인 것인지, segment_id가
  있으면 그 세그먼트가 같은 문서에 속하는지 확인해 다른 사용자의 데이터에 행을 붙이지 못하게 한다.
- users는 auth.users를 따라가는 사본이므로 본인 행 읽기만 허용한다(쓰기는 서버 측).
- Alembic이 public에 만드는 alembic_version도 Supabase Data API로 노출되므로 RLS를 켜고
  anon·authenticated의 권한을 회수한다.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-11 12:30:00.000000

"""

from collections.abc import Sequence

from alembic import op

revision: str = "0002"
down_revision: str | Sequence[str] | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

VERSION_TABLE = "alembic_version"

REQUIRE_SUPABASE_OBJECTS = """
DO $$
BEGIN
    IF to_regprocedure('auth.uid()') IS NULL
        OR NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'anon')
        OR NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'authenticated') THEN
        RAISE EXCEPTION 'auth.uid() 또는 anon/authenticated 역할이 없다'
            USING HINT = 'Supabase가 아닌 Postgres라면 먼저 '
                         '"uv run python scripts/bootstrap_local_postgres.py"를 실행한다.';
    END IF;
END
$$;
"""

UID = "(select auth.uid())"
OWNS_DOCUMENT = (
    f"EXISTS (SELECT 1 FROM public.documents d WHERE d.id = document_id AND d.user_id = {UID})"
)
OWNS_VOCABULARY = (
    f"EXISTS (SELECT 1 FROM public.vocabulary v WHERE v.id = vocabulary_id AND v.user_id = {UID})"
)
OWNS_ROW = f"user_id = {UID}"


def segment_in_document(table: str) -> str:
    # 서브쿼리 안의 document_id는 s.document_id로 해석되므로 바깥 행은 테이블 이름으로 가리킨다.
    return (
        f"({table}.segment_id IS NULL OR EXISTS (SELECT 1 FROM public.document_segments s "
        f"WHERE s.id = {table}.segment_id AND s.document_id = {table}.document_id))"
    )


# 테이블 -> (명령, USING: 읽기·수정·삭제 대상 행, WITH CHECK: 새로 쓰는 행)
POLICIES: dict[str, tuple[str, str, str | None]] = {
    "users": ("SELECT", f"id = {UID}", None),
    "user_preferences": ("ALL", OWNS_ROW, OWNS_ROW),
    "documents": ("ALL", OWNS_ROW, OWNS_ROW),
    "document_contents": ("ALL", OWNS_DOCUMENT, OWNS_DOCUMENT),
    "document_segments": ("ALL", OWNS_DOCUMENT, OWNS_DOCUMENT),
    "translations": (
        "ALL",
        OWNS_ROW,
        f"{OWNS_ROW} AND (document_id IS NULL OR {OWNS_DOCUMENT}) "
        f"AND {segment_in_document('translations')}",
    ),
    "vocabulary": ("ALL", OWNS_ROW, OWNS_ROW),
    "vocabulary_contexts": (
        "ALL",
        OWNS_VOCABULARY,
        f"{OWNS_VOCABULARY} AND {OWNS_DOCUMENT} AND {segment_in_document('vocabulary_contexts')}",
    ),
    "vocabulary_reviews": ("ALL", OWNS_VOCABULARY, OWNS_VOCABULARY),
    "annotations": (
        "ALL",
        OWNS_DOCUMENT,
        f"{OWNS_DOCUMENT} AND {segment_in_document('annotations')}",
    ),
    "reading_sessions": ("ALL", OWNS_ROW, f"{OWNS_ROW} AND {OWNS_DOCUMENT}"),
}


def _policy_name(table: str) -> str:
    return f"{table}_owner"


def upgrade() -> None:
    op.execute(REQUIRE_SUPABASE_OBJECTS)
    for table, (command, using, check) in POLICIES.items():
        op.execute(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")
        with_check = f" WITH CHECK ({check})" if check else ""
        op.execute(
            f"CREATE POLICY {_policy_name(table)} ON public.{table} "
            f"FOR {command} TO authenticated USING ({using}){with_check}"
        )
    # 정책 없이 RLS만 켜면 소유자(마이그레이션 실행 역할) 외에는 아무 행도 접근하지 못한다.
    op.execute(f"ALTER TABLE public.{VERSION_TABLE} ENABLE ROW LEVEL SECURITY")
    op.execute(f"REVOKE ALL ON TABLE public.{VERSION_TABLE} FROM anon, authenticated")


def downgrade() -> None:
    # alembic_version은 downgrade 후에도 남으므로 회수한 권한은 돌려주지 않는다.
    op.execute(f"ALTER TABLE public.{VERSION_TABLE} DISABLE ROW LEVEL SECURITY")
    for table in reversed(POLICIES):
        op.execute(f"DROP POLICY IF EXISTS {_policy_name(table)} ON public.{table}")
        op.execute(f"ALTER TABLE public.{table} DISABLE ROW LEVEL SECURITY")
