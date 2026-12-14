"""ai_cache vocabulary

개인별 예문(PRD 2.7) 캐시를 ai_cache에 둘 수 있게 한다. 새 테이블은 없으며 RLS는 0005의 정책
(user_id 기준)을 그대로 쓴다.

- ai_cache.vocabulary_id: 결과를 만든 저장 단어(FK vocabulary ON DELETE CASCADE, 인덱스). 단어를
  지우면 그 단어의 캐시도 지워진다.
- ai_cache.document_id를 NULL 허용으로 바꾼다. 개인별 예문은 문서가 아니라 단어에 묶인다(문맥이 없는
  단어도 있다).
- CHECK ck_ai_cache_one_source: document_id와 vocabulary_id 중 정확히 하나만 값이 있다. 기존 행은
  모두 document_id가 있으므로 통과한다.

되돌리면 vocabulary_id로 묶인 캐시 행(개인별 예문)을 먼저 지운 뒤 0008의 ai_cache로 돌아간다.

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-13 15:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009"
down_revision: str | Sequence[str] | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("ai_cache", sa.Column("vocabulary_id", sa.UUID(), nullable=True))
    op.create_foreign_key(
        "ai_cache_vocabulary_id_fkey",
        "ai_cache",
        "vocabulary",
        ["vocabulary_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_index("ix_ai_cache_vocabulary_id", "ai_cache", ["vocabulary_id"], unique=False)
    op.alter_column("ai_cache", "document_id", nullable=True)
    op.create_check_constraint(
        "ck_ai_cache_one_source", "ai_cache", "num_nonnulls(document_id, vocabulary_id) = 1"
    )


def downgrade() -> None:
    op.execute("DELETE FROM ai_cache WHERE vocabulary_id IS NOT NULL")
    op.drop_constraint("ck_ai_cache_one_source", "ai_cache", type_="check")
    op.alter_column("ai_cache", "document_id", nullable=False)
    op.drop_index("ix_ai_cache_vocabulary_id", table_name="ai_cache")
    op.drop_constraint("ai_cache_vocabulary_id_fkey", "ai_cache", type_="foreignkey")
    op.drop_column("ai_cache", "vocabulary_id")
