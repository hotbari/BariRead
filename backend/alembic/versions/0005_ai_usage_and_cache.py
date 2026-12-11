"""ai usage and cache

AI 호출 사용량(ai_usage)과 결과 캐시(ai_cache)를 더한다(PRD 6.4 비용 최적화).

- ai_usage: 요청마다 한 행(사용자, 종류, 모델, 입력·출력 토큰, 캐시 적중 여부, 시각). 일일 한도는
  이 표에서 오늘(UTC) 캐시 적중이 아닌 행을 센다.
- ai_cache: 사용자별 캐시. (user_id, cache_key) UNIQUE. 만든 문서를 지우면 함께 지워진다.
- RLS: 둘 다 authenticated 역할에 본인 행 읽기(SELECT)만 허용한다. 쓰기는 서버만 한다.
  클라이언트가 사용량 행을 지워 한도를 피하거나 캐시에 임의 결과를 넣지 못하게 한다. anon에는 정책이
  없어 아무 행도 보이지 않는다.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-11 21:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005"
down_revision: str | Sequence[str] | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OWNS_ROW = "user_id = (select auth.uid())"
TABLES = ("ai_usage", "ai_cache")


def upgrade() -> None:
    op.create_table(
        "ai_usage",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("model", sa.String(length=100), nullable=False),
        sa.Column("input_tokens", sa.Integer(), server_default="0", nullable=False),
        sa.Column("output_tokens", sa.Integer(), server_default="0", nullable=False),
        sa.Column("cache_hit", sa.Boolean(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("input_tokens >= 0 AND output_tokens >= 0", name="ck_ai_usage_tokens"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_ai_usage_user_id_created_at", "ai_usage", ["user_id", "created_at"], unique=False
    )
    op.create_table(
        "ai_cache",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("document_id", sa.UUID(), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("cache_key", sa.String(length=64), nullable=False),
        sa.Column("model", sa.String(length=100), nullable=False),
        sa.Column("prompt_version", sa.String(length=32), nullable=False),
        sa.Column("result", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "cache_key", name="uq_ai_cache_user_key"),
    )
    op.create_index("ix_ai_cache_document_id", "ai_cache", ["document_id"], unique=False)

    for table in TABLES:
        op.execute(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY {table}_owner ON public.{table} "
            f"FOR SELECT TO authenticated USING ({OWNS_ROW})"
        )


def downgrade() -> None:
    for table in reversed(TABLES):
        op.execute(f"DROP POLICY IF EXISTS {table}_owner ON public.{table}")
    op.drop_index("ix_ai_cache_document_id", table_name="ai_cache")
    op.drop_table("ai_cache")
    op.drop_index("ix_ai_usage_user_id_created_at", table_name="ai_usage")
    op.drop_table("ai_usage")
