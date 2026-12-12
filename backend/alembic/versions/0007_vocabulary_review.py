"""vocabulary review

어휘 저장·문맥 축적과 간격 반복 복습에 필요한 컬럼을 더한다(PRD 2.5, 2.6). 새 테이블은 없으며 RLS는
0002의 정책을 그대로 쓴다.

- vocabulary.normalized_lemma: 중복 판단 키(기본형을 NFC 정규화·앞뒤 공백 제거·소문자로 바꾼 값).
  같은 사용자의 같은 기본형은 한 행이다. 표면형이 같아도 기본형이 다른 단어(left: leave/left)가
  있으므로 (user_id, term) UNIQUE를 (user_id, normalized_lemma) UNIQUE로 바꾼다. 기존 행은
  lemma(없으면 term)로 채운다.
- vocabulary.next_review_at을 NOT NULL로 바꾼다. 저장할 때 첫 복습일(저장 다음 날)을 정하므로 모든
  단어에 복습 일정이 있다. 값이 없던 기존 행은 created_at 다음 날로 채운다.
- vocabulary.note(사용자 메모), etymology_uncertain(어원이 불확실하다는 AI 표시, PRD 9.3),
  review_step(지금 복습 간격의 단계 번호, 0부터).
- vocabulary_contexts.start_offset·end_offset(세그먼트 안의 위치, 코드 포인트 기준)과 created_at.
  (vocabulary_id, segment_id, start_offset) UNIQUE로 같은 위치를 다시 저장해도 문맥이 한 행이다.

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-13 10:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007"
down_revision: str | Sequence[str] | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("vocabulary", sa.Column("normalized_lemma", sa.String(length=255), nullable=True))
    op.execute(
        "UPDATE vocabulary "
        "SET normalized_lemma = lower(btrim(normalize(coalesce(lemma, term), NFC)))"
    )
    op.alter_column("vocabulary", "normalized_lemma", nullable=False)
    op.execute(
        "UPDATE vocabulary SET next_review_at = created_at + interval '1 day' "
        "WHERE next_review_at IS NULL"
    )
    op.alter_column("vocabulary", "next_review_at", nullable=False)
    op.drop_constraint("uq_vocabulary_user_term", "vocabulary", type_="unique")
    op.create_unique_constraint(
        "uq_vocabulary_user_normalized_lemma", "vocabulary", ["user_id", "normalized_lemma"]
    )
    op.add_column("vocabulary", sa.Column("note", sa.Text(), nullable=True))
    op.add_column(
        "vocabulary",
        sa.Column(
            "etymology_uncertain", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
    )
    op.add_column(
        "vocabulary",
        sa.Column("review_step", sa.Integer(), server_default=sa.text("0"), nullable=False),
    )
    op.create_check_constraint("ck_vocabulary_review_step", "vocabulary", "review_step >= 0")

    op.add_column("vocabulary_contexts", sa.Column("start_offset", sa.Integer(), nullable=True))
    op.add_column("vocabulary_contexts", sa.Column("end_offset", sa.Integer(), nullable=True))
    op.add_column(
        "vocabulary_contexts",
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_unique_constraint(
        "uq_vocabulary_contexts_position",
        "vocabulary_contexts",
        ["vocabulary_id", "segment_id", "start_offset"],
    )


def downgrade() -> None:
    op.drop_constraint("uq_vocabulary_contexts_position", "vocabulary_contexts", type_="unique")
    op.drop_column("vocabulary_contexts", "created_at")
    op.drop_column("vocabulary_contexts", "end_offset")
    op.drop_column("vocabulary_contexts", "start_offset")

    op.drop_constraint("ck_vocabulary_review_step", "vocabulary", type_="check")
    op.drop_column("vocabulary", "review_step")
    op.drop_column("vocabulary", "etymology_uncertain")
    op.drop_column("vocabulary", "note")
    op.alter_column("vocabulary", "next_review_at", nullable=True)
    op.drop_constraint("uq_vocabulary_user_normalized_lemma", "vocabulary", type_="unique")
    # 기본형이 달라 따로 저장된 같은 표면형(term)이 있으면 실패한다. 그 행을 정리한 뒤 되돌린다.
    op.create_unique_constraint("uq_vocabulary_user_term", "vocabulary", ["user_id", "term"])
    op.drop_column("vocabulary", "normalized_lemma")
