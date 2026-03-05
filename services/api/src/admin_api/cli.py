"""Admin CLI tools — accessible via ``python -m admin_api <command>``.

Commands:
  hash-password          Prompt for a password and print its Argon2id hash.
  check-dns --domain X   Check MX, SPF, DKIM, DMARC for a domain.
  create-user            Interactive user + mailbox creation.
  create-mailbox         Create a shared or system mailbox.
  create-apikey          Create an API key for a user.
  queue-status           Print outbound queue statistics.
  migrate                Run Alembic database migrations (upgrade head).
"""

import argparse
import asyncio
import getpass
import secrets
import sys
import uuid

from argon2 import PasswordHasher

ph = PasswordHasher()


# ---------------------------------------------------------------------------
# hash-password
# ---------------------------------------------------------------------------


def cmd_hash_password(args: argparse.Namespace) -> None:
    """Prompt for a password and print the Argon2id hash."""
    password = getpass.getpass("Enter password: ")
    if not password:
        print("Error: empty password", file=sys.stderr)
        sys.exit(1)
    confirm = getpass.getpass("Confirm password: ")
    if password != confirm:
        print("Error: passwords do not match", file=sys.stderr)
        sys.exit(1)
    hashed = ph.hash(password)
    print(hashed)


# ---------------------------------------------------------------------------
# check-dns
# ---------------------------------------------------------------------------


def cmd_check_dns(args: argparse.Namespace) -> None:
    """Run DNS checks for a domain and print results."""
    try:
        from admin_api.routes.domains import verify_domain_dns
    except ImportError:
        print("Error: could not import DNS verification utilities", file=sys.stderr)
        sys.exit(1)

    domain = args.domain
    print(f"Checking DNS for: {domain}")
    print("-" * 40)

    result = verify_domain_dns(domain)

    checks = [
        ("MX", result.mx_verified),
        ("SPF", result.spf_verified),
        ("DKIM", result.dkim_verified),
        ("DMARC", result.dmarc_verified),
    ]

    for name, passed in checks:
        status = "PASS" if passed else "FAIL"
        print(f"  {name:8s} {status}")

    all_pass = all(passed for _, passed in checks)
    print("-" * 40)
    print(f"Overall: {'ALL PASS' if all_pass else 'SOME FAILED'}")


# ---------------------------------------------------------------------------
# create-user (async)
# ---------------------------------------------------------------------------


def cmd_create_user(args: argparse.Namespace) -> None:
    """Create a user + personal mailbox interactively."""
    asyncio.run(_create_user_async(args))


async def _create_user_async(args: argparse.Namespace) -> None:
    from mail_common.config import BaseConfig
    from mail_common.database import create_engine, create_session_factory
    from mail_common.models import Domain, ImapFolder, Mailbox, Role, User, UserRole
    from mail_common.models.mailbox import MailboxType

    config = BaseConfig()
    engine = create_engine(config.database_url)
    session_factory = create_session_factory(engine)

    username = args.username
    email = args.email.lower()

    # Password
    password = getpass.getpass("Enter password: ")
    if not password or len(password) < 8:
        print("Error: password must be at least 8 characters", file=sys.stderr)
        sys.exit(1)
    confirm = getpass.getpass("Confirm password: ")
    if password != confirm:
        print("Error: passwords do not match", file=sys.stderr)
        sys.exit(1)

    password_hash = ph.hash(password)

    async with session_factory() as session:
        # Check domain
        from sqlalchemy import select

        domain_name = email.rsplit("@", 1)[1] if "@" in email else ""
        result = await session.execute(
            select(Domain).where(Domain.name == domain_name, Domain.is_active.is_(True))
        )
        domain = result.scalar_one_or_none()
        if domain is None:
            print(f"Error: domain '{domain_name}' not found or inactive", file=sys.stderr)
            sys.exit(1)

        # Check uniqueness
        result = await session.execute(select(User).where(User.username == username))
        if result.scalar_one_or_none():
            print(f"Error: username '{username}' already exists", file=sys.stderr)
            sys.exit(1)

        result = await session.execute(select(User).where(User.primary_email == email))
        if result.scalar_one_or_none():
            print(f"Error: email '{email}' already registered", file=sys.stderr)
            sys.exit(1)

        # Create user
        user = User(
            username=username,
            primary_email=email,
            password_hash=password_hash,
        )
        session.add(user)
        await session.flush()

        # Create personal mailbox
        mailbox = Mailbox(
            address=email,
            domain_id=domain.id,
            owner_id=user.id,
            type=MailboxType.PERSONAL,
        )
        session.add(mailbox)
        await session.flush()

        # Create default IMAP folders
        for folder_name in ("INBOX", "Sent", "Drafts", "Trash", "Junk"):
            session.add(ImapFolder(mailbox_id=mailbox.id, name=folder_name))

        # Assign mailbox_user role
        result = await session.execute(select(Role).where(Role.name == "mailbox_user"))
        role = result.scalar_one_or_none()
        if role:
            session.add(
                UserRole(
                    user_id=user.id,
                    role_id=role.id,
                    scope={"mailboxes": [email]},
                )
            )

        await session.commit()

        print(f"User created: {username} ({user.id})")
        print(f"Mailbox: {email} ({mailbox.id})")

    await engine.dispose()


# ---------------------------------------------------------------------------
# create-mailbox (async)
# ---------------------------------------------------------------------------


def cmd_create_mailbox(args: argparse.Namespace) -> None:
    """Create a shared or system mailbox."""
    asyncio.run(_create_mailbox_async(args))


async def _create_mailbox_async(args: argparse.Namespace) -> None:
    from mail_common.config import BaseConfig
    from mail_common.database import create_engine, create_session_factory
    from mail_common.models import Domain, ImapFolder, Mailbox
    from mail_common.models.mailbox import MailboxType

    config = BaseConfig()
    engine = create_engine(config.database_url)
    session_factory = create_session_factory(engine)

    address = args.address.lower()
    mbox_type = MailboxType(args.type)

    async with session_factory() as session:
        from sqlalchemy import select

        # Validate domain
        domain_name = address.rsplit("@", 1)[1] if "@" in address else ""
        result = await session.execute(
            select(Domain).where(Domain.name == domain_name, Domain.is_active.is_(True))
        )
        domain = result.scalar_one_or_none()
        if domain is None:
            print(f"Error: domain '{domain_name}' not found or inactive", file=sys.stderr)
            sys.exit(1)

        # Check uniqueness
        result = await session.execute(select(Mailbox).where(Mailbox.address == address))
        if result.scalar_one_or_none():
            print(f"Error: mailbox '{address}' already exists", file=sys.stderr)
            sys.exit(1)

        mailbox = Mailbox(
            address=address,
            domain_id=domain.id,
            owner_id=None,
            type=mbox_type,
        )
        session.add(mailbox)
        await session.flush()

        # Create default IMAP folders
        for folder_name in ("INBOX", "Sent", "Drafts", "Trash", "Junk"):
            session.add(ImapFolder(mailbox_id=mailbox.id, name=folder_name))

        await session.commit()

        print(f"Mailbox created: {address} (type={mbox_type.value}, id={mailbox.id})")

    await engine.dispose()


# ---------------------------------------------------------------------------
# create-apikey (async)
# ---------------------------------------------------------------------------


def cmd_create_apikey(args: argparse.Namespace) -> None:
    """Create an API key for a user."""
    asyncio.run(_create_apikey_async(args))


async def _create_apikey_async(args: argparse.Namespace) -> None:
    from mail_common.config import BaseConfig
    from mail_common.database import create_engine, create_session_factory
    from mail_common.models import ApiKey, User

    config = BaseConfig()
    engine = create_engine(config.database_url)
    session_factory = create_session_factory(engine)

    user_id = uuid.UUID(args.user)
    name = args.name

    # Generate the raw key: ms_<32 random chars>
    raw_key = f"ms_{secrets.token_urlsafe(24)}"
    prefix = raw_key[:8]
    hashed = ph.hash(raw_key)

    async with session_factory() as session:
        user = await session.get(User, user_id)
        if user is None:
            print(f"Error: user {user_id} not found", file=sys.stderr)
            sys.exit(1)

        api_key = ApiKey(
            user_id=user_id,
            name=name,
            key_prefix=prefix,
            hashed_key=hashed,
            allowed_protocols=["smtp", "imap"],
        )
        session.add(api_key)
        await session.commit()

        print(f"API key created for user {user.username}:")
        print(f"  Name:   {name}")
        print(f"  Key:    {raw_key}")
        print(f"  Prefix: {prefix}")
        print()
        print("IMPORTANT: Save this key now. It will not be shown again.")

    await engine.dispose()


# ---------------------------------------------------------------------------
# queue-status (async)
# ---------------------------------------------------------------------------


def cmd_queue_status(args: argparse.Namespace) -> None:
    """Print outbound queue statistics."""
    asyncio.run(_queue_status_async())


async def _queue_status_async() -> None:
    from sqlalchemy import func, select

    from mail_common.config import BaseConfig
    from mail_common.database import create_engine, create_session_factory
    from mail_common.models.queue import OutboundMessage

    config = BaseConfig()
    engine = create_engine(config.database_url)
    session_factory = create_session_factory(engine)

    async with session_factory() as session:
        result = await session.execute(
            select(OutboundMessage.status, func.count()).group_by(OutboundMessage.status)
        )
        counts = {str(status.value): count for status, count in result.all()}
        total = sum(counts.values())

    await engine.dispose()

    print("Outbound Queue Status")
    print("=" * 30)
    for status_name in ("pending", "sending", "sent", "failed", "deferred"):
        count = counts.get(status_name, 0)
        print(f"  {status_name:12s} {count:>6d}")
    print("-" * 30)
    print(f"  {'total':12s} {total:>6d}")


# ---------------------------------------------------------------------------
# migrate
# ---------------------------------------------------------------------------


def cmd_migrate(args: argparse.Namespace) -> None:
    """Run Alembic database migrations (upgrade head)."""
    import subprocess

    result = subprocess.run(
        ["alembic", "upgrade", "head"],
        capture_output=True,
        text=True,
    )
    print(result.stdout)
    if result.returncode != 0:
        print(result.stderr, file=sys.stderr)
        sys.exit(result.returncode)
    print("Migration complete.")


# ---------------------------------------------------------------------------
# Main parser
# ---------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    """Build the CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="admin_api",
        description="Mail Server Admin CLI Tools",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    # hash-password
    subparsers.add_parser("hash-password", help="Hash a password with Argon2id")

    # check-dns
    dns_parser = subparsers.add_parser("check-dns", help="Check DNS records for a domain")
    dns_parser.add_argument("--domain", required=True, help="Domain to check")

    # create-user
    cu_parser = subparsers.add_parser("create-user", help="Create a user + mailbox")
    cu_parser.add_argument("--username", required=True, help="Username")
    cu_parser.add_argument("--email", required=True, help="Primary email address")

    # create-mailbox
    cm_parser = subparsers.add_parser("create-mailbox", help="Create a shared/system mailbox")
    cm_parser.add_argument(
        "--address", required=True, help="Mailbox address (e.g., info@example.com)"
    )
    cm_parser.add_argument(
        "--type",
        required=True,
        choices=["shared", "system"],
        help="Mailbox type",
    )

    # create-apikey
    ak_parser = subparsers.add_parser("create-apikey", help="Create an API key for a user")
    ak_parser.add_argument("--user", required=True, help="User UUID")
    ak_parser.add_argument("--name", required=True, help="Key label (e.g., 'Thunderbird laptop')")

    # queue-status
    subparsers.add_parser("queue-status", help="Print outbound queue statistics")

    # migrate
    subparsers.add_parser("migrate", help="Run Alembic migrations (upgrade head)")

    return parser


COMMAND_MAP = {
    "hash-password": cmd_hash_password,
    "check-dns": cmd_check_dns,
    "create-user": cmd_create_user,
    "create-mailbox": cmd_create_mailbox,
    "create-apikey": cmd_create_apikey,
    "queue-status": cmd_queue_status,
    "migrate": cmd_migrate,
}


def main() -> None:
    """Entry point for the CLI."""
    parser = build_parser()
    args = parser.parse_args()
    handler = COMMAND_MAP.get(args.command)
    if handler is None:
        parser.print_help()
        sys.exit(1)
    handler(args)
