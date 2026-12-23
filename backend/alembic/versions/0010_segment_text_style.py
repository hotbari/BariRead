"""document_segments text style

PDF 문단의 굵게·기울임을 번역문에도 같게 보여 주려고 문단 단위 서식을 둔다(문단 글자 대부분이
굵거나 기울었으면 true). 기존 행은 false이며, 문서를 다시 처리하면 채워진다.

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-23 18:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0010"
down_revision: str | Sequence[str] | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    for name in ("bold", "italic"):
        op.add_column(
            "document_segments",
            sa.Column(name, sa.Boolean(), nullable=False, server_default=sa.text("false")),
        )


def downgrade() -> None:
    op.drop_column("document_segments", "italic")
    op.drop_column("document_segments", "bold")
