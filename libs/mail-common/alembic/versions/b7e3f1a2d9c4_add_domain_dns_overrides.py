"""add domain_dns_overrides table

Revision ID: b7e3f1a2d9c4
Revises: a522b88cbce8
Create Date: 2026-03-07 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "b7e3f1a2d9c4"
down_revision: str = "a522b88cbce8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "domain_dns_overrides",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "domain_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("domains.id", ondelete="CASCADE"),
            unique=True,
            nullable=False,
        ),
        # DKIM
        sa.Column("dkim_record_type", sa.String(10), nullable=True, comment="cname | txt"),
        sa.Column(
            "dkim_cname_target",
            sa.String(255),
            nullable=True,
            comment="Custom CNAME target for DKIM delegation",
        ),
        # SPF
        sa.Column(
            "spf_extra_includes",
            sa.Text,
            nullable=True,
            comment="Comma-separated extra SPF include domains",
        ),
        # DMARC
        sa.Column(
            "dmarc_policy", sa.String(20), nullable=True, comment="none | quarantine | reject"
        ),
        sa.Column("dmarc_sp", sa.String(20), nullable=True, comment="Subdomain policy"),
        sa.Column("dmarc_pct", sa.Integer, nullable=True, comment="Percentage 0-100"),
        sa.Column("dmarc_rua", sa.String(255), nullable=True, comment="Aggregate report address"),
        sa.Column("dmarc_ruf", sa.String(255), nullable=True, comment="Forensic report address"),
        # DMARC advanced fields
        sa.Column("dmarc_adkim", sa.String(1), nullable=True, comment="DKIM alignment: r (relaxed) | s (strict)"),
        sa.Column("dmarc_aspf", sa.String(1), nullable=True, comment="SPF alignment: r (relaxed) | s (strict)"),
        sa.Column("dmarc_fo", sa.String(10), nullable=True, comment="Failure reporting options: 0|1|d|s"),
        sa.Column("dmarc_rf", sa.String(10), nullable=True, comment="Report format: afrf"),
        sa.Column("dmarc_ri", sa.Integer, nullable=True, comment="Report interval in seconds (default 86400)"),
        # MTA-STS
        sa.Column("mta_sts_mode", sa.String(20), nullable=True, comment="testing | enforce | none"),
        # TLS-RPT
        sa.Column("tls_rpt_rua", sa.String(255), nullable=True, comment="TLS-RPT report address"),
        # Raw overrides
        sa.Column("raw_spf", sa.Text, nullable=True, comment="Raw SPF TXT record value (overrides generated)"),
        sa.Column("raw_dkim", sa.Text, nullable=True, comment="Raw DKIM TXT record value (overrides generated)"),
        sa.Column("raw_dmarc", sa.Text, nullable=True, comment="Raw DMARC TXT record value (overrides generated)"),
        sa.Column("raw_mta_sts", sa.Text, nullable=True, comment="Raw MTA-STS TXT record value (overrides generated)"),
        sa.Column("raw_tls_rpt", sa.Text, nullable=True, comment="Raw TLS-RPT TXT record value (overrides generated)"),
        # Flags
        sa.Column(
            "use_global_defaults",
            sa.Boolean,
            nullable=False,
            server_default=sa.text("false"),
            comment="If true, ignore all overrides and use global defaults",
        ),
        # Timestamps
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            onupdate=sa.func.now(),
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_table("domain_dns_overrides")
