"""enable row level security

사용자 소유 테이블마다 RLS를 켜고 Supabase auth.uid() 기준 정책을 둔다.

- 정책은 Supabase의 authenticated 역할에만 적용한다. anon 역할에는 정책이 없으므로 아무 행도
  보이지 않는다. service_role과 테이블 소유자(FastAPI가 쓰는 접속)는 RLS를 우회하므로
  API 계층도 항상 user_id로 거른다(backend/README.md).
- auth.uid()는 Supabase가 제공하는 함수다. 이 마이그레이션은 만들지 않으며, 일반 Postgres에서
  돌릴 때는 호출 측이 먼저 준비해야 한다(tests/postgres.py의 Supabase 대체물).
- (select auth.uid())로 감싸 행마다가 아니라 쿼리당 한 번만 평가되게 한다(Supabase 권장).
- user_id 열이 없는 테이블은 부모(documents, vocabulary)의 소유자를 EXISTS로 확인한다.
  documents를 가리키는 테이블은 쓰기(WITH CHECK)에서도 그 문서가 본인 것인지 확인해
  다른 사용자의 문서에 행을 붙이지 못하게 한다.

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

UID = "(select auth.uid())"
OWNS_DOCUMENT = (
    f"EXISTS (SELECT 1 FROM public.documents d WHERE d.id = document_id AND d.user_id = {UID})"
)
OWNS_VOCABULARY = (
    f"EXISTS (SELECT 1 FROM public.vocabulary v WHERE v.id = vocabulary_id AND v.user_id = {UID})"
)
OWNS_ROW = f"user_id = {UID}"

# 테이블 -> (USING: 읽기·수정·삭제 대상 행, WITH CHECK: 새로 쓰는 행)
POLICIES: dict[str, tuple[str, str]] = {
    "users": (f"id = {UID}", f"id = {UID}"),
    "user_preferences": (OWNS_ROW, OWNS_ROW),
    "documents": (OWNS_ROW, OWNS_ROW),
    "document_contents": (OWNS_DOCUMENT, OWNS_DOCUMENT),
    "document_segments": (OWNS_DOCUMENT, OWNS_DOCUMENT),
    "translations": (OWNS_ROW, f"{OWNS_ROW} AND (document_id IS NULL OR {OWNS_DOCUMENT})"),
    "vocabulary": (OWNS_ROW, OWNS_ROW),
    "vocabulary_contexts": (OWNS_VOCABULARY, f"{OWNS_VOCABULARY} AND {OWNS_DOCUMENT}"),
    "vocabulary_reviews": (OWNS_VOCABULARY, OWNS_VOCABULARY),
    "annotations": (OWNS_DOCUMENT, OWNS_DOCUMENT),
    "reading_sessions": (OWNS_ROW, f"{OWNS_ROW} AND {OWNS_DOCUMENT}"),
}


def _policy_name(table: str) -> str:
    return f"{table}_owner_all"


def upgrade() -> None:
    for table, (using, check) in POLICIES.items():
        op.execute(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY {_policy_name(table)} ON public.{table} "
            f"FOR ALL TO authenticated USING ({using}) WITH CHECK ({check})"
        )


def downgrade() -> None:
    for table in reversed(POLICIES):
        op.execute(f"DROP POLICY IF EXISTS {_policy_name(table)} ON public.{table}")
        op.execute(f"ALTER TABLE public.{table} DISABLE ROW LEVEL SECURITY")
