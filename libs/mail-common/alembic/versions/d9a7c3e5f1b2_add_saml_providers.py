"""add saml_providers table and SAML enum value to provider_type

Revision ID: d9a7c3e5f1b2
Revises: c8f4e2a1b3d5
Create Date: 2026-03-10 14:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "d9a7c3e5f1b2"
down_revision: str | None = "c8f4e2a1b3d5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Add 'saml' value to the provider_type enum
    op.execute("ALTER TYPE provider_type ADD VALUE IF NOT EXISTS 'saml'")

    op.create_table(
        "saml_providers",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("slug", sa.String(255), nullable=False, unique=True),
        # IdP metadata
        sa.Column("idp_entity_id", sa.Text, nullable=False),
        sa.Column("idp_sso_url", sa.Text, nullable=False),
        sa.Column("idp_slo_url", sa.Text, nullable=True),
        sa.Column("idp_x509_cert", sa.Text, nullable=False),
        sa.Column("idp_x509_cert_multi", postgresql.JSON, nullable=True),
        # SP metadata
        sa.Column("sp_entity_id", sa.Text, nullable=True),
        sa.Column("sp_acs_url", sa.Text, nullable=True),
        sa.Column("sp_slo_url", sa.Text, nullable=True),
        sa.Column("sp_x509_cert", sa.Text, nullable=True),
        sa.Column("sp_private_key_encrypted", sa.LargeBinary, nullable=True),
        # Attribute mapping
        sa.Column(
            "attr_email",
            sa.String(500),
            nullable=False,
            server_default="urn:oid:0.9.2342.19200300.100.1.3",
        ),
        sa.Column(
            "attr_name",
            sa.String(500),
            nullable=False,
            server_default="urn:oid:2.5.4.42",
        ),
        sa.Column(
            "attr_uid",
            sa.String(500),
            nullable=False,
            server_default="urn:oid:0.9.2342.19200300.100.1.1",
        ),
        sa.Column("attr_groups", sa.String(500), nullable=True),
        # Group-to-role mapping
        sa.Column("group_role_mapping", postgresql.JSON, nullable=True),
        sa.Column(
            "sync_roles_on_login", sa.Boolean, nullable=False, server_default=sa.text("false")
        ),
        # Flags
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.text("true")),
        sa.Column("display_order", sa.Integer, nullable=False, server_default=sa.text("0")),
        sa.Column(
            "want_assertions_signed", sa.Boolean, nullable=False, server_default=sa.text("true")
        ),
        sa.Column(
            "authn_requests_signed", sa.Boolean, nullable=False, server_default=sa.text("false")
        ),
        sa.Column(
            "want_assertions_encrypted", sa.Boolean, nullable=False, server_default=sa.text("false")
        ),
        sa.Column(
            "want_name_id_encrypted", sa.Boolean, nullable=False, server_default=sa.text("false")
        ),
        # Timestamps
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )

    op.create_index("ix_saml_providers_slug", "saml_providers", ["slug"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_saml_providers_slug", table_name="saml_providers")
    op.drop_table("saml_providers")
    # Note: PostgreSQL does not support removing enum values.
    # The 'saml' value in provider_type will remain but is harmless.
