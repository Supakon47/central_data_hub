"""Recorded moves of objects between rooms, exhibitions, conservation and loans.

Revision ID: 0004_object_movements
Revises: 0003_users
"""

import sqlalchemy as sa
from alembic import op

revision = "0004_object_movements"
down_revision = "0003_users"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "object_movements",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("record_id", sa.Integer(), nullable=True),
        sa.Column("registration_no", sa.String(length=255), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("room_id", sa.Integer(), nullable=True),
        sa.Column("room_name", sa.String(length=255), nullable=True),
        sa.Column("position", sa.String(length=255), nullable=True),
        sa.Column("place_text", sa.String(length=500), nullable=True),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("moved_at", sa.Date(), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("document_ref", sa.String(length=255), nullable=True),
        sa.Column("recorded_by", sa.String(length=100), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancelled_by", sa.String(length=100), nullable=True),
        sa.Column("cancel_reason", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["record_id"], ["records.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    for column in ("record_id", "registration_no", "status", "moved_at"):
        op.create_index(op.f(f"ix_object_movements_{column}"), "object_movements", [column])


def downgrade() -> None:
    for column in ("record_id", "registration_no", "status", "moved_at"):
        op.drop_index(op.f(f"ix_object_movements_{column}"), table_name="object_movements")
    op.drop_table("object_movements")
