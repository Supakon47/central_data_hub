"""Staff user accounts, and who made each location-match decision.

Revision ID: 0003_users
Revises: 0002_sheet_role
"""

import sqlalchemy as sa
from alembic import op

revision = "0003_users"
down_revision = "0002_sheet_role"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("username", sa.String(length=64), nullable=False),
        sa.Column("display_name", sa.String(length=255), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_users_username"), "users", ["username"], unique=True)
    with op.batch_alter_table("location_match_reviews") as batch:
        batch.add_column(sa.Column("reviewed_by", sa.String(length=100), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("location_match_reviews") as batch:
        batch.drop_column("reviewed_by")
    op.drop_index(op.f("ix_users_username"), table_name="users")
    op.drop_table("users")
