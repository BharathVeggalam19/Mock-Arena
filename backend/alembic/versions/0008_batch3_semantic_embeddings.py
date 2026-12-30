"""batch 3 semantic rag embeddings

Revision ID: 0008_batch3_semantic_emb
Revises: 0007_batch1_sec_marks
Create Date: 2026-12-29 15:45:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0008_batch3_semantic_emb"
down_revision: Union[str, Sequence[str], None] = "0007_batch1_sec_marks"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "document_chunks", sa.Column("embedding_provider", sa.String(length=40), nullable=True)
    )
    op.add_column(
        "document_chunks", sa.Column("embedding_model", sa.String(length=100), nullable=True)
    )
    op.add_column(
        "document_chunks", sa.Column("embedding_dimensions", sa.Integer(), nullable=True)
    )
    op.create_index(
        op.f("ix_document_chunks_embedding_model"),
        "document_chunks",
        ["embedding_model"],
        unique=False,
    )
    op.create_index(
        op.f("ix_document_chunks_embedding_provider"),
        "document_chunks",
        ["embedding_provider"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_document_chunks_embedding_provider"), table_name="document_chunks")
    op.drop_index(op.f("ix_document_chunks_embedding_model"), table_name="document_chunks")
    op.drop_column("document_chunks", "embedding_dimensions")
    op.drop_column("document_chunks", "embedding_model")
    op.drop_column("document_chunks", "embedding_provider")
