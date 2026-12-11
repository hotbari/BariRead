"""document processing

본문 추출(처리) 결과를 documents에 남기는 컬럼을 더한다(PRD 2.2 문서 상태, 6.1 문서 처리).

- failure_code, failure_message: FAILED 사유 코드와 사용자에게 보여 줄 문장
- processing_started_at: 마지막으로 PROCESSING이 된 시각(오래 멈춘 처리를 가려 재처리하기 위함)
- published_date: 웹 아티클 발행일
- title_is_default: 제목이 사용자가 정한 값이 아닌가(추출한 메타데이터로 바꿔도 되는가).
  기존 행은 사용자가 정한 제목으로 본다(false).
- author_is_default: 작성자가 사용자가 정한(또는 지운) 값이 아닌가. 기존 행은 false.

RLS 정책은 바뀌지 않는다.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-11 18:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | Sequence[str] | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("documents", sa.Column("failure_code", sa.String(length=32), nullable=True))
    op.add_column("documents", sa.Column("failure_message", sa.Text(), nullable=True))
    op.add_column(
        "documents",
        sa.Column("processing_started_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column("documents", sa.Column("published_date", sa.Date(), nullable=True))
    op.add_column(
        "documents",
        sa.Column(
            "title_is_default", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
    )
    op.add_column(
        "documents",
        sa.Column(
            "author_is_default", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
    )


def downgrade() -> None:
    op.drop_column("documents", "author_is_default")
    op.drop_column("documents", "title_is_default")
    op.drop_column("documents", "published_date")
    op.drop_column("documents", "processing_started_at")
    op.drop_column("documents", "failure_message")
    op.drop_column("documents", "failure_code")
