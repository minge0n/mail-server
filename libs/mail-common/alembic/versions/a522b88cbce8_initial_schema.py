"""initial schema

Revision ID: a522b88cbce8
Revises:
Create Date: 2026-03-05 10:45:46.875597

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "a522b88cbce8"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # --- Enums ---
    user_status = postgresql.ENUM(
        "active", "suspended", "deleted", name="user_status", create_type=False
    )
    user_status.create(op.get_bind(), checkfirst=True)
    provider_type = postgresql.ENUM("local", "oidc", name="provider_type", create_type=False)
    provider_type.create(op.get_bind(), checkfirst=True)
    mailbox_type = postgresql.ENUM(
        "personal", "shared", "system", name="mailbox_type", create_type=False
    )
    mailbox_type.create(op.get_bind(), checkfirst=True)
    message_direction = postgresql.ENUM(
        "inbound", "outbound", name="message_direction", create_type=False
    )
    message_direction.create(op.get_bind(), checkfirst=True)
    message_status = postgresql.ENUM(
        "received",
        "filtering",
        "delivered",
        "rejected",
        "quarantined",
        "failed",
        name="message_status",
        create_type=False,
    )
    message_status.create(op.get_bind(), checkfirst=True)
    spam_action = postgresql.ENUM(
        "accept", "quarantine", "reject", name="spam_action", create_type=False
    )
    spam_action.create(op.get_bind(), checkfirst=True)
    outbound_status = postgresql.ENUM(
        "pending",
        "sending",
        "sent",
        "failed",
        "deferred",
        name="outbound_status",
        create_type=False,
    )
    outbound_status.create(op.get_bind(), checkfirst=True)

    # --- users ---
    op.create_table(
        "users",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("username", sa.String(255), unique=True, nullable=False),
        sa.Column("primary_email", sa.String(255), unique=True, nullable=False),
        sa.Column("display_name", sa.String(255), nullable=True),
        sa.Column("password_hash", sa.Text, nullable=True),
        sa.Column("status", user_status, nullable=False, server_default="active"),
        sa.Column("preferred_language", sa.String(5), nullable=False, server_default="en"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )

    # --- domains (needs to exist before mailboxes) ---
    op.create_table(
        "domains",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.String(255), unique=True, nullable=False),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default="true"),
        sa.Column("catch_all_mailbox_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("mx_verified", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("spf_verified", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("dkim_verified", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("dmarc_verified", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("ptr_verified", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("mta_sts_verified", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("tls_rpt_verified", sa.Boolean, nullable=False, server_default="false"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )

    # --- mailboxes ---
    op.create_table(
        "mailboxes",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("address", sa.String(255), unique=True, nullable=False),
        sa.Column(
            "domain_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("domains.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "owner_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("type", mailbox_type, nullable=False),
        sa.Column("quota_bytes", sa.Integer, nullable=False, server_default="0"),
        sa.Column("used_bytes", sa.Integer, nullable=False, server_default="0"),
        sa.Column("max_aliases", sa.Integer, nullable=False, server_default="0"),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default="true"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("ix_mailboxes_domain_id", "mailboxes", ["domain_id"])
    op.create_index("ix_mailboxes_owner_id", "mailboxes", ["owner_id"])

    # Add FK from domains.catch_all_mailbox_id -> mailboxes.id (deferred)
    op.create_foreign_key(
        "fk_domains_catch_all",
        "domains",
        "mailboxes",
        ["catch_all_mailbox_id"],
        ["id"],
        ondelete="SET NULL",
    )

    # --- email_aliases ---
    op.create_table(
        "email_aliases",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "mailbox_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("mailboxes.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("alias_address", sa.String(255), unique=True, nullable=False),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default="true"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("ix_email_aliases_mailbox_id", "email_aliases", ["mailbox_id"])

    # --- auth_provider_links ---
    op.create_table(
        "auth_provider_links",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("provider_type", provider_type, nullable=False),
        sa.Column("provider_name", sa.String(100), nullable=False, server_default="local"),
        sa.Column("provider_user_id", sa.String(255), nullable=True),
        sa.Column("metadata_json", sa.Text, nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_unique_constraint(
        "uq_auth_provider_link",
        "auth_provider_links",
        ["provider_type", "provider_name", "provider_user_id"],
    )
    op.create_index("ix_apl_user_id", "auth_provider_links", ["user_id"])

    # --- api_keys ---
    op.create_table(
        "api_keys",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("key_prefix", sa.String(8), nullable=False),
        sa.Column("hashed_key", sa.Text, nullable=False),
        sa.Column("allowed_protocols", postgresql.ARRAY(sa.String(10)), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default="true"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("ix_api_keys_user_id", "api_keys", ["user_id"])
    op.create_index("ix_api_keys_prefix", "api_keys", ["key_prefix"])

    # --- roles ---
    op.create_table(
        "roles",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.String(100), unique=True, nullable=False),
        sa.Column("description", sa.Text, nullable=True),
        sa.Column("is_system", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default="true"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )

    # --- policies ---
    op.create_table(
        "policies",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.String(100), unique=True, nullable=False),
        sa.Column("description", sa.Text, nullable=True),
        sa.Column("document", postgresql.JSON, nullable=False),
        sa.Column("is_system", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default="true"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )

    # --- role_policies (M:N) ---
    op.create_table(
        "role_policies",
        sa.Column(
            "role_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("roles.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "policy_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("policies.id", ondelete="CASCADE"),
            primary_key=True,
        ),
    )
    op.create_index("ix_role_policies_role_id", "role_policies", ["role_id"])
    op.create_index("ix_role_policies_policy_id", "role_policies", ["policy_id"])

    # --- user_roles ---
    op.create_table(
        "user_roles",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "role_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("roles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("scope", postgresql.JSON, nullable=True),
        sa.Column(
            "granted_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "granted_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index(
        "uq_user_role_scope",
        "user_roles",
        ["user_id", "role_id", sa.text("COALESCE(scope::text, '')")],
        unique=True,
    )
    op.create_index("ix_user_roles_user_id", "user_roles", ["user_id"])
    op.create_index("ix_user_roles_role_id", "user_roles", ["role_id"])

    # --- server_config ---
    op.create_table(
        "server_config",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("namespace", sa.String(100), nullable=False),
        sa.Column("key", sa.String(100), nullable=False),
        sa.Column("value", postgresql.JSON, nullable=True),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.create_unique_constraint("uq_server_config_ns_key", "server_config", ["namespace", "key"])
    op.create_index("ix_server_config_ns_key", "server_config", ["namespace", "key"])

    # --- config_history ---
    op.create_table(
        "config_history",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "config_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("server_config.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("old_value", postgresql.JSON, nullable=True),
        sa.Column("new_value", postgresql.JSON, nullable=True),
        sa.Column(
            "changed_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "changed_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )

    # --- messages ---
    op.create_table(
        "messages",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("sender", sa.String(255), nullable=False),
        sa.Column("recipients", postgresql.JSON, nullable=False),
        sa.Column("subject", sa.Text, nullable=True),
        sa.Column("raw", sa.LargeBinary, nullable=False),
        sa.Column("size", sa.Integer, nullable=False),
        sa.Column("direction", message_direction, nullable=False),
        sa.Column("status", message_status, nullable=False, server_default="received"),
        sa.Column("spam_score", sa.Float, nullable=True),
        sa.Column("spam_action", spam_action, nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("ix_messages_direction_status", "messages", ["direction", "status"])

    # --- imap_folders ---
    op.create_table(
        "imap_folders",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "mailbox_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("mailboxes.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("uid_validity", sa.Integer, nullable=False, server_default="1"),
        sa.Column("uid_next", sa.Integer, nullable=False, server_default="1"),
        sa.Column("message_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column("recent_count", sa.Integer, nullable=False, server_default="0"),
    )
    op.create_index("ix_imap_folders_mailbox_id", "imap_folders", ["mailbox_id"])

    # --- imap_folder_messages ---
    op.create_table(
        "imap_folder_messages",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "folder_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("imap_folders.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "message_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("messages.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("uid", sa.Integer, nullable=False),
        sa.Column("flags", postgresql.JSON, nullable=False, server_default="[]"),
        sa.Column(
            "internal_date",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index("ix_ifm_folder_uid", "imap_folder_messages", ["folder_id", "uid"])
    op.create_index("ix_ifm_folder_flags", "imap_folder_messages", ["folder_id"])

    # --- outbound_messages ---
    op.create_table(
        "outbound_messages",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "message_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("messages.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("sender", sa.String(255), nullable=False),
        sa.Column("recipient", sa.String(255), nullable=False),
        sa.Column("status", outbound_status, nullable=False, server_default="pending"),
        sa.Column("retry_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column("next_retry_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text, nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("ix_outbound_status_retry", "outbound_messages", ["status", "next_retry_at"])

    # --- certificates ---
    op.create_table(
        "certificates",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("domain", sa.String(255), nullable=False),
        sa.Column("fullchain_pem", sa.Text, nullable=False),
        sa.Column("privkey_pem", sa.Text, nullable=False),
        sa.Column("issuer", sa.String(50), nullable=False),
        sa.Column("not_before", sa.DateTime(timezone=True), nullable=False),
        sa.Column("not_after", sa.DateTime(timezone=True), nullable=False),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default="true"),
        sa.Column("auto_renew", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("acme_account_key", sa.Text, nullable=True),
        sa.Column("renewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("ix_certificates_domain", "certificates", ["domain"])

    # --- acme_challenges ---
    op.create_table(
        "acme_challenges",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "certificate_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("certificates.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("token", sa.String(255), nullable=False),
        sa.Column("key_authorization", sa.Text, nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("ix_acme_challenges_token", "acme_challenges", ["token"])

    # --- dkim_keys ---
    op.create_table(
        "dkim_keys",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "domain_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("domains.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("selector", sa.String(255), nullable=False),
        sa.Column("private_key_pem", sa.Text, nullable=False),
        sa.Column("public_key_dns", sa.Text, nullable=False),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("rotated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("domain_id", "selector", name="uq_dkim_keys_domain_selector"),
    )

    # --- tls_report_entries ---
    op.create_table(
        "tls_report_entries",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("recipient_domain", sa.String(255), nullable=False),
        sa.Column("policy_type", sa.String(50), nullable=False),
        sa.Column("policy_string", postgresql.JSON, nullable=False, server_default="[]"),
        sa.Column("policy_domain", sa.String(255), nullable=False),
        sa.Column("mx_host", sa.String(255), nullable=False),
        sa.Column("result_type", sa.String(100), nullable=False),
        sa.Column("sending_mta_ip", sa.String(45), nullable=False),
        sa.Column("receiving_mx", sa.String(255), nullable=False),
        sa.Column("receiving_ip", sa.String(45), nullable=True),
        sa.Column("failure_reason", sa.String(500), nullable=True),
        sa.Column("is_success", sa.Boolean, nullable=False, server_default="false"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("ix_tls_report_entries_recipient_domain", "tls_report_entries", ["recipient_domain"])
    op.create_index("ix_tls_report_entries_created_at", "tls_report_entries", ["created_at"])


def downgrade() -> None:
    op.drop_table("tls_report_entries")
    op.drop_table("dkim_keys")
    op.drop_table("acme_challenges")
    op.drop_table("certificates")
    op.drop_table("outbound_messages")
    op.drop_table("imap_folder_messages")
    op.drop_table("imap_folders")
    op.drop_table("messages")
    op.drop_table("config_history")
    op.drop_table("server_config")
    op.drop_table("user_roles")
    op.drop_table("role_policies")
    op.drop_table("policies")
    op.drop_table("roles")
    op.drop_table("api_keys")
    op.drop_table("auth_provider_links")
    op.drop_table("email_aliases")
    op.drop_constraint("fk_domains_catch_all", "domains", type_="foreignkey")
    op.drop_table("mailboxes")
    op.drop_table("domains")
    op.drop_table("users")

    op.execute("DROP TYPE IF EXISTS outbound_status")
    op.execute("DROP TYPE IF EXISTS spam_action")
    op.execute("DROP TYPE IF EXISTS message_status")
    op.execute("DROP TYPE IF EXISTS message_direction")
    op.execute("DROP TYPE IF EXISTS mailbox_type")
    op.execute("DROP TYPE IF EXISTS provider_type")
    op.execute("DROP TYPE IF EXISTS user_status")
