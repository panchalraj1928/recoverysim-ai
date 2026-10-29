"""add_supabase_auth_user_id_and_auth_provider

Revision ID: 3b98c1f0d23a
Revises: 07442ea18c41
Create Date: 2026-10-28 01:15:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "3b98c1f0d23a"
down_revision: Union[str, None] = "07442ea18c41"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Add supabase_auth_user_id to map Supabase Auth UUID to internal user record
    op.add_column(
        "users",
        sa.Column("supabase_auth_user_id", sa.String(length=64), nullable=True),
    )
    op.create_index(
        "ix_users_supabase_auth_user_id",
        "users",
        ["supabase_auth_user_id"],
        unique=True,
    )

    # 2. Add auth_provider to explicitly distinguish local vs Supabase accounts
    op.add_column(
        "users",
        sa.Column("auth_provider", sa.String(length=32), nullable=False, server_default="local"),
    )

    # 3. Allow hashed_password to be nullable for Supabase-managed users
    with op.batch_alter_table("users") as batch_op:
        batch_op.alter_column(
            "hashed_password",
            existing_type=sa.String(length=255),
            nullable=True,
        )


def downgrade() -> None:
    with op.batch_alter_table("users") as batch_op:
        batch_op.alter_column(
            "hashed_password",
            existing_type=sa.String(length=255),
            nullable=False,
        )

    op.drop_index("ix_users_supabase_auth_user_id", table_name="users")
    op.drop_column("users", "auth_provider")
    op.drop_column("users", "supabase_auth_user_id")
