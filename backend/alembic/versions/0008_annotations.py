"""annotations

독서 중 하이라이트·메모(PRD 5.2 annotations, Flow E)에 필요한 컬럼과 제약을 더한다.
새 테이블은 없으며 RLS는 0002의 정책을 그대로 쓴다.

- annotations.start_offset·end_offset: 세그먼트 original_text 안의 선택 위치(코드 포인트 기준, 끝은
  포함하지 않음). 기존 행에는 위치가 없으므로 NULL을 허용한다.
- annotations.color에 허용 값 CHECK(YELLOW·GREEN·BLUE·PINK). NULL은 CHECK를 통과한다(기존 행).

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-13 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008"
down_revision: str | Sequence[str] | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("annotations", sa.Column("start_offset", sa.Integer(), nullable=True))
    op.add_column("annotations", sa.Column("end_offset", sa.Integer(), nullable=True))
    op.create_check_constraint(
        "ck_annotations_color", "annotations", "color IN ('YELLOW', 'GREEN', 'BLUE', 'PINK')"
    )


def downgrade() -> None:
    op.drop_constraint("ck_annotations_color", "annotations", type_="check")
    op.drop_column("annotations", "end_offset")
    op.drop_column("annotations", "start_offset")
