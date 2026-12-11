"""create initial tables

PRD 5.2의 11개 테이블을 만든다.

Revision ID: 0001
Revises:
Create Date: 2026-12-11 12:17:34.962997

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    # users.id는 Supabase auth.users.id와 같은 값이다. 인증은 Supabase Auth가 맡으므로
    # password_hash는 두지 않는다(PRD 5.2 "외부 인증 서비스" 조항).
    # auth.users로의 FK는 auth.users가 있을 때(Supabase)만 건다. auth 스키마가 없는 일반
    # Postgres(로컬 테스트, CI)에서도 같은 마이그레이션이 돌아야 하기 때문이다.
    # auth.users 행이 지워지면 앱 사용자와 그 데이터도 CASCADE로 함께 지운다
    # (PRD 9.1 사용자 데이터 삭제).
    op.execute(
        """
        DO $$
        BEGIN
            IF to_regclass('auth.users') IS NOT NULL THEN
                ALTER TABLE public.users
                    ADD CONSTRAINT users_id_auth_users_fkey
                    FOREIGN KEY (id) REFERENCES auth.users (id) ON DELETE CASCADE;
            END IF;
        END
        $$;
        """
    )
    op.create_table(
        "documents",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("author", sa.Text(), nullable=True),
        sa.Column("source_url", sa.Text(), nullable=True),
        sa.Column("file_path", sa.Text(), nullable=True),
        sa.Column("document_type", sa.String(length=16), nullable=False),
        sa.Column("source_language", sa.String(length=16), nullable=True),
        sa.Column("status", sa.String(length=16), server_default="UPLOADED", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("document_type IN ('PDF', 'WEB')", name="ck_documents_document_type"),
        sa.CheckConstraint(
            "status IN ('UPLOADED', 'PROCESSING', 'READY', 'FAILED')", name="ck_documents_status"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_documents_user_id"), "documents", ["user_id"], unique=False)
    op.create_table(
        "user_preferences",
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("source_language", sa.String(length=16), server_default="en", nullable=False),
        sa.Column("target_language", sa.String(length=16), server_default="ko", nullable=False),
        sa.Column("learning_goal", sa.String(length=255), nullable=True),
        sa.Column("daily_review_limit", sa.Integer(), nullable=True),
        sa.Column("proficiency_level", sa.String(length=32), nullable=True),
        sa.CheckConstraint("daily_review_limit > 0", name="ck_user_preferences_daily_review_limit"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id"),
    )
    op.create_table(
        "vocabulary",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("term", sa.String(length=255), nullable=False),
        sa.Column("lemma", sa.String(length=255), nullable=True),
        sa.Column("part_of_speech", sa.String(length=32), nullable=True),
        sa.Column("definition", sa.Text(), nullable=True),
        sa.Column("etymology", sa.Text(), nullable=True),
        sa.Column("related_words", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("example_sentences", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("status", sa.String(length=16), server_default="NEW", nullable=False),
        sa.Column("next_review_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('NEW', 'LEARNING', 'MASTERED')", name="ck_vocabulary_status"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "term", name="uq_vocabulary_user_term"),
    )
    op.create_index(
        "ix_vocabulary_user_id_next_review_at",
        "vocabulary",
        ["user_id", "next_review_at"],
        unique=False,
    )
    # 가정: PRD에 document_contents 컬럼 정의가 없어 추출 원문 전체를 담는
    # 최소 구조(id, document_id, content, created_at)로 둔다.
    op.create_table(
        "document_contents",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("document_id", sa.UUID(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_document_contents_document_id"), "document_contents", ["document_id"], unique=False
    )
    op.create_table(
        "document_segments",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("document_id", sa.UUID(), nullable=False),
        sa.Column("segment_index", sa.Integer(), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=True),
        sa.Column("original_text", sa.Text(), nullable=False),
        sa.Column("translation", sa.Text(), nullable=True),
        sa.Column("start_offset", sa.Integer(), nullable=True),
        sa.Column("end_offset", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("document_id", "segment_index", name="uq_document_segments_order"),
    )
    op.create_table(
        "reading_sessions",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("document_id", sa.UUID(), nullable=False),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_position", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.CheckConstraint(
            "ended_at IS NULL OR ended_at >= started_at", name="ck_reading_sessions_period"
        ),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_reading_sessions_document_id"), "reading_sessions", ["document_id"], unique=False
    )
    op.create_index(
        op.f("ix_reading_sessions_user_id"), "reading_sessions", ["user_id"], unique=False
    )
    op.create_table(
        "vocabulary_reviews",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("vocabulary_id", sa.UUID(), nullable=False),
        sa.Column("rating", sa.String(length=8), nullable=False),
        sa.Column(
            "reviewed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("next_review_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("interval_days", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "rating IN ('AGAIN', 'HARD', 'GOOD', 'EASY')", name="ck_vocabulary_reviews_rating"
        ),
        sa.CheckConstraint("interval_days >= 0", name="ck_vocabulary_reviews_interval_days"),
        sa.ForeignKeyConstraint(["vocabulary_id"], ["vocabulary.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_vocabulary_reviews_vocabulary_id_reviewed_at",
        "vocabulary_reviews",
        ["vocabulary_id", "reviewed_at"],
        unique=False,
    )
    op.create_table(
        "annotations",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("document_id", sa.UUID(), nullable=False),
        sa.Column("segment_id", sa.UUID(), nullable=True),
        sa.Column("annotation_type", sa.String(length=16), nullable=False),
        sa.Column("selected_text", sa.Text(), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("color", sa.String(length=32), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "annotation_type IN ('HIGHLIGHT', 'NOTE')", name="ck_annotations_annotation_type"
        ),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["segment_id"], ["document_segments.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_annotations_segment_id"), "annotations", ["segment_id"], unique=False)
    op.create_index(
        op.f("ix_annotations_document_id"), "annotations", ["document_id"], unique=False
    )
    op.create_table(
        "translations",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("document_id", sa.UUID(), nullable=True),
        sa.Column("segment_id", sa.UUID(), nullable=True),
        sa.Column("source_text", sa.Text(), nullable=False),
        sa.Column("translated_text", sa.Text(), nullable=False),
        sa.Column("source_language", sa.String(length=16), nullable=False),
        sa.Column("target_language", sa.String(length=16), nullable=False),
        sa.Column("model", sa.String(length=100), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["segment_id"], ["document_segments.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_translations_segment_id"), "translations", ["segment_id"], unique=False
    )
    op.create_index(
        op.f("ix_translations_document_id"), "translations", ["document_id"], unique=False
    )
    op.create_index(op.f("ix_translations_user_id"), "translations", ["user_id"], unique=False)
    op.create_table(
        "vocabulary_contexts",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("vocabulary_id", sa.UUID(), nullable=False),
        sa.Column("document_id", sa.UUID(), nullable=False),
        sa.Column("segment_id", sa.UUID(), nullable=True),
        sa.Column("original_sentence", sa.Text(), nullable=False),
        sa.Column("contextual_meaning", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["segment_id"], ["document_segments.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["vocabulary_id"], ["vocabulary.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_vocabulary_contexts_segment_id"),
        "vocabulary_contexts",
        ["segment_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_vocabulary_contexts_document_id"),
        "vocabulary_contexts",
        ["document_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_vocabulary_contexts_vocabulary_id"),
        "vocabulary_contexts",
        ["vocabulary_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_vocabulary_contexts_vocabulary_id"), table_name="vocabulary_contexts")
    op.drop_index(op.f("ix_vocabulary_contexts_document_id"), table_name="vocabulary_contexts")
    op.drop_index(op.f("ix_vocabulary_contexts_segment_id"), table_name="vocabulary_contexts")
    op.drop_table("vocabulary_contexts")
    op.drop_index(op.f("ix_translations_user_id"), table_name="translations")
    op.drop_index(op.f("ix_translations_document_id"), table_name="translations")
    op.drop_index(op.f("ix_translations_segment_id"), table_name="translations")
    op.drop_table("translations")
    op.drop_index(op.f("ix_annotations_document_id"), table_name="annotations")
    op.drop_index(op.f("ix_annotations_segment_id"), table_name="annotations")
    op.drop_table("annotations")
    op.drop_index(
        "ix_vocabulary_reviews_vocabulary_id_reviewed_at", table_name="vocabulary_reviews"
    )
    op.drop_table("vocabulary_reviews")
    op.drop_index(op.f("ix_reading_sessions_user_id"), table_name="reading_sessions")
    op.drop_index(op.f("ix_reading_sessions_document_id"), table_name="reading_sessions")
    op.drop_table("reading_sessions")
    op.drop_table("document_segments")
    op.drop_index(op.f("ix_document_contents_document_id"), table_name="document_contents")
    op.drop_table("document_contents")
    op.drop_index("ix_vocabulary_user_id_next_review_at", table_name="vocabulary")
    op.drop_table("vocabulary")
    op.drop_table("user_preferences")
    op.drop_index(op.f("ix_documents_user_id"), table_name="documents")
    op.drop_table("documents")
    op.drop_table("users")
