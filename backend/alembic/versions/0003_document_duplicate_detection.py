"""document duplicate detection

documents에 업로드 파일의 SHA-256(content_hash)을 두고, 같은 사용자가 같은 파일이나 같은 URL을
다시 등록하지 못하게 사용자별 UNIQUE 부분 인덱스를 건다(PRD 2.2 중복 등록 감지).
다른 사용자의 같은 파일·URL은 허용한다. RLS 정책은 바뀌지 않는다.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-11 16:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | Sequence[str] | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("documents", sa.Column("content_hash", sa.String(length=64), nullable=True))
    op.create_index(
        "uq_documents_user_content_hash",
        "documents",
        ["user_id", "content_hash"],
        unique=True,
        postgresql_where=sa.text("content_hash IS NOT NULL"),
    )
    op.create_index(
        "uq_documents_user_source_url",
        "documents",
        ["user_id", "source_url"],
        unique=True,
        postgresql_where=sa.text("source_url IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("uq_documents_user_source_url", table_name="documents")
    op.drop_index("uq_documents_user_content_hash", table_name="documents")
    op.drop_column("documents", "content_hash")
