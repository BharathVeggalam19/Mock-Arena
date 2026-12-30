"""phase 5 coding evaluation engine

Revision ID: 0005_phase5_coding_engine
Revises: 0004_phase4_documents_rag
Create Date: 2026-12-29 13:35:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0005_phase5_coding_engine"
down_revision: Union[str, Sequence[str], None] = "0004_phase4_documents_rag"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("questions", sa.Column("coding_metadata", sa.JSON(), nullable=True))

    op.create_table(
        "code_submissions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("question_id", sa.Uuid(), nullable=False),
        sa.Column("attempt_id", sa.Uuid(), nullable=True),
        sa.Column("mode", sa.String(length=20), nullable=False, server_default="submit"),
        sa.Column("language", sa.String(length=30), nullable=False, server_default="python"),
        sa.Column("source_code", sa.Text(), nullable=False),
        sa.Column("custom_input", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=40), nullable=False, server_default="queued"),
        sa.Column("passed_test_cases", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_test_cases", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("marks_awarded", sa.Float(), nullable=False, server_default="0"),
        sa.Column("max_marks", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("execution_time_ms", sa.Integer(), nullable=True),
        sa.Column("memory_used_kb", sa.Integer(), nullable=True),
        sa.Column("stdout", sa.Text(), nullable=True),
        sa.Column("stderr", sa.Text(), nullable=True),
        sa.Column("test_results", sa.JSON(), nullable=False),
        sa.Column("is_final_submission", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["attempt_id"], ["attempts.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["question_id"], ["questions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_code_submissions_attempt_id"), "code_submissions", ["attempt_id"], unique=False)
    op.create_index(op.f("ix_code_submissions_question_id"), "code_submissions", ["question_id"], unique=False)
    op.create_index(op.f("ix_code_submissions_status"), "code_submissions", ["status"], unique=False)
    op.create_index(op.f("ix_code_submissions_user_id"), "code_submissions", ["user_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_code_submissions_user_id"), table_name="code_submissions")
    op.drop_index(op.f("ix_code_submissions_status"), table_name="code_submissions")
    op.drop_index(op.f("ix_code_submissions_question_id"), table_name="code_submissions")
    op.drop_index(op.f("ix_code_submissions_attempt_id"), table_name="code_submissions")
    op.drop_table("code_submissions")
    op.drop_column("questions", "coding_metadata")
