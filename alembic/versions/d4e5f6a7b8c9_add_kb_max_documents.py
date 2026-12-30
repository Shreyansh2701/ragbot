"""Add max_documents column to knowledge_bases.

Revision ID: d4e5f6a7b8c9
Revises: c3d4e5f6a7b8
Create Date: 2026-12-30 14:58:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d4e5f6a7b8c9"
down_revision: Union[str, Sequence[str], None] = "c3d4e5f6a7b8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table("knowledge_bases"):
        return
    cols = {c["name"] for c in inspector.get_columns("knowledge_bases")}
    if "max_documents" not in cols:
        op.add_column(
            "knowledge_bases",
            sa.Column("max_documents", sa.Integer(), nullable=False, server_default="3"),
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table("knowledge_bases"):
        return
    cols = {c["name"] for c in inspector.get_columns("knowledge_bases")}
    if "max_documents" in cols:
        op.drop_column("knowledge_bases", "max_documents")
