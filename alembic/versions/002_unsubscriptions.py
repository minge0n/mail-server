"""add unsubscriptions table and unsubscribe_method enum

Revision ID: 002_unsubscriptions
Revises: 001_initial
Create Date: 2026-03-17
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "002_unsubscriptions"
down_revision: Union[str, None] = "001_initial"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Create enum type
    unsubscribe_method = postgresql.ENUM(
        "one_click", "mailto", "landing_page", "admin", "api",
        name="unsubscribe_method",
        create_type=False,
    )
    unsubscribe_method.create(op.get_bind(), checkfirst=True)

    op.create_table(
        "unsubscriptions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "list_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("mailing_lists.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("address", sa.String(255), nullable=False),
        sa.Column("token", sa.String(64), unique=True, nullable=False),
        sa.Column(
            "method",
            sa.Enum(
                "one_click", "mailto", "landing_page", "admin", "api",
                name="unsubscribe_method",
            ),
            nullable=True,
        ),
        sa.Column("ip_address", sa.String(45), nullable=True),
        sa.Column("user_agent", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index("ix_unsub_token", "unsubscriptions", ["token"])
    op.create_index(
        "ix_unsub_list_address",
        "unsubscriptions",
        ["list_id", "address"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("ix_unsub_list_address", table_name="unsubscriptions")
    op.drop_index("ix_unsub_token", table_name="unsubscriptions")
    op.drop_table("unsubscriptions")
    op.execute("DROP TYPE IF EXISTS unsubscribe_method")
