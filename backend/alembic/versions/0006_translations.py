"""translations

선택 영역 번역 캐시, 전체 번역 진행 상태, 응답 없는 AI 실패 기록을 더한다(PRD 2.4, 5.2, 6.4).

- translations: cache_key·prompt_version·terms(용어 설명)·context(번역에 쓴 문맥). 같은 입력은
  사용자마다 한 행((user_id, cache_key) UNIQUE).
- document_segments: 전체 번역의 문단별 상태 translation_status(DONE·FAILED, 대기는 NULL)와
  translation_failure_code. 번역문은 기존 translation 컬럼에 둔다.
- full_translation_jobs: 문서마다 한 행인 전체 번역 작업(상태, 실행 표시 run_id, 중단 사유, 진행
  시각). RLS는 authenticated 역할에 본인 행 읽기(SELECT)만 허용한다(쓰기는 서버만).
- ai_usage.no_response: 공급자가 토큰을 돌려주지 않은 실패. 기존 행은 false다.

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-11 23:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006"
down_revision: str | Sequence[str] | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OWNS_ROW = "user_id = (select auth.uid())"


def upgrade() -> None:
    op.add_column("translations", sa.Column("cache_key", sa.String(length=64), nullable=True))
    op.add_column("translations", sa.Column("prompt_version", sa.String(length=32), nullable=True))
    op.add_column(
        "translations",
        sa.Column(
            "terms",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
    )
    op.add_column(
        "translations",
        sa.Column("context", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    op.create_unique_constraint(
        "uq_translations_user_cache_key", "translations", ["user_id", "cache_key"]
    )

    op.add_column(
        "document_segments",
        sa.Column("translation_status", sa.String(length=16), nullable=True),
    )
    op.add_column(
        "document_segments",
        sa.Column("translation_failure_code", sa.String(length=32), nullable=True),
    )
    op.create_check_constraint(
        "ck_document_segments_translation_status",
        "document_segments",
        "translation_status IN ('DONE', 'FAILED')",
    )

    op.create_table(
        "full_translation_jobs",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("document_id", sa.UUID(), nullable=False),
        sa.Column("target_language", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("run_id", sa.UUID(), nullable=True),
        sa.Column("stop_code", sa.String(length=32), nullable=True),
        sa.Column("resets_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "status IN ('RUNNING', 'PAUSED', 'COMPLETED')", name="ck_full_translation_jobs_status"
        ),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("document_id", name="uq_full_translation_jobs_document"),
    )
    op.create_index(op.f("ix_full_translation_jobs_user_id"), "full_translation_jobs", ["user_id"])
    op.execute("ALTER TABLE public.full_translation_jobs ENABLE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY full_translation_jobs_owner ON public.full_translation_jobs "
        f"FOR SELECT TO authenticated USING ({OWNS_ROW})"
    )

    op.add_column(
        "ai_usage",
        sa.Column("no_response", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )


def downgrade() -> None:
    op.drop_column("ai_usage", "no_response")

    op.execute("DROP POLICY IF EXISTS full_translation_jobs_owner ON public.full_translation_jobs")
    op.drop_index(op.f("ix_full_translation_jobs_user_id"), table_name="full_translation_jobs")
    op.drop_table("full_translation_jobs")

    op.drop_constraint(
        "ck_document_segments_translation_status", "document_segments", type_="check"
    )
    op.drop_column("document_segments", "translation_failure_code")
    op.drop_column("document_segments", "translation_status")

    op.drop_constraint("uq_translations_user_cache_key", "translations", type_="unique")
    op.drop_column("translations", "context")
    op.drop_column("translations", "terms")
    op.drop_column("translations", "prompt_version")
    op.drop_column("translations", "cache_key")
