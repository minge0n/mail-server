"""Per-domain DNS override settings.

Allows each domain to customize DNS-related configuration (DKIM record type,
SPF extra includes, DMARC policy, MTA-STS mode, TLS-RPT address, etc.)
instead of relying solely on the global ``dns.*`` server_config defaults.

When building the DNS guide or verifying DNS records, the system first checks
for a ``DomainDnsOverride`` row for the domain.  Any non-NULL field in the
override takes precedence; NULL fields fall back to the global default.
"""

import uuid

from sqlalchemy import Boolean, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from mail_common.models.base import Base, TimestampMixin, generate_uuid


class DomainDnsOverride(Base, TimestampMixin):
    """Per-domain DNS configuration overrides.

    Every column (except ``id`` and ``domain_id``) is nullable.
    A NULL value means "use the global default from ``server_config.dns.*``".
    """

    __tablename__ = "domain_dns_overrides"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=generate_uuid
    )
    domain_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("domains.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )

    # --- DKIM ---
    dkim_record_type: Mapped[str | None] = mapped_column(
        String(10), nullable=True, comment="cname | txt"
    )
    dkim_cname_target: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
        comment="Custom CNAME target for DKIM delegation (e.g. dkim.mailprovider.com)",
    )

    # --- SPF ---
    spf_extra_includes: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="Comma-separated extra SPF include domains",
    )

    # --- DMARC ---
    dmarc_policy: Mapped[str | None] = mapped_column(
        String(20), nullable=True, comment="none | quarantine | reject"
    )
    dmarc_sp: Mapped[str | None] = mapped_column(
        String(20), nullable=True, comment="Subdomain policy"
    )
    dmarc_pct: Mapped[int | None] = mapped_column(
        Integer, nullable=True, comment="Percentage 0-100"
    )
    dmarc_rua: Mapped[str | None] = mapped_column(
        String(255), nullable=True, comment="Aggregate report address"
    )
    dmarc_ruf: Mapped[str | None] = mapped_column(
        String(255), nullable=True, comment="Forensic report address"
    )

    # --- DMARC advanced fields ---
    dmarc_adkim: Mapped[str | None] = mapped_column(
        String(1), nullable=True, comment="DKIM alignment: r (relaxed) | s (strict)"
    )
    dmarc_aspf: Mapped[str | None] = mapped_column(
        String(1), nullable=True, comment="SPF alignment: r (relaxed) | s (strict)"
    )
    dmarc_fo: Mapped[str | None] = mapped_column(
        String(10), nullable=True, comment="Failure reporting options: 0|1|d|s (comma-separated)"
    )
    dmarc_rf: Mapped[str | None] = mapped_column(
        String(10), nullable=True, comment="Report format: afrf"
    )
    dmarc_ri: Mapped[int | None] = mapped_column(
        Integer, nullable=True, comment="Report interval in seconds (default 86400)"
    )

    # --- MTA-STS ---
    mta_sts_mode: Mapped[str | None] = mapped_column(
        String(20), nullable=True, comment="testing | enforce | none"
    )

    # --- TLS-RPT ---
    tls_rpt_rua: Mapped[str | None] = mapped_column(
        String(255), nullable=True, comment="TLS-RPT report address"
    )

    # --- Raw overrides (take precedence over generated values) ---
    raw_spf: Mapped[str | None] = mapped_column(
        Text, nullable=True, comment="Raw SPF TXT record value (overrides generated)"
    )
    raw_dkim: Mapped[str | None] = mapped_column(
        Text, nullable=True, comment="Raw DKIM TXT record value (overrides generated)"
    )
    raw_dmarc: Mapped[str | None] = mapped_column(
        Text, nullable=True, comment="Raw DMARC TXT record value (overrides generated)"
    )
    raw_mta_sts: Mapped[str | None] = mapped_column(
        Text, nullable=True, comment="Raw MTA-STS TXT record value (overrides generated)"
    )
    raw_tls_rpt: Mapped[str | None] = mapped_column(
        Text, nullable=True, comment="Raw TLS-RPT TXT record value (overrides generated)"
    )

    # --- Flags ---
    use_global_defaults: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
        comment="If true, ignore all overrides and use global defaults",
    )

    # Relationships
    domain: Mapped["Domain"] = relationship(  # type: ignore[name-defined]  # noqa: F821
        "Domain", back_populates="dns_override"
    )

    def __repr__(self) -> str:
        return f"<DomainDnsOverride(domain_id={self.domain_id})>"
