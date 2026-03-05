"""Auth service entrypoint.

Supports two modes:
1. Server mode (default): ``python -m auth_service`` — runs uvicorn on port 8081.
2. CLI mode: ``python -m auth_service create-admin --email X --password Y``

See .plans/00-mvp-dashboard.md (MVP-D-02) for CLI specification.
"""

import argparse
import asyncio
import getpass
import sys

import uvicorn


def _run_server() -> None:
    """Start the auth service with uvicorn."""
    uvicorn.run(
        "auth_service.main:app",
        host="0.0.0.0",
        port=8081,
        log_level="info",
        access_log=True,
    )


async def _run_create_admin(email: str, password: str) -> None:
    """Run the create-admin CLI command.

    Creates an admin user directly in the DB with super_admin + mailbox_user roles.
    """
    from auth_service.bootstrap import cli_create_admin, seed_rbac_data
    from mail_common.config import BaseConfig
    from mail_common.database import create_engine, create_session_factory
    from mail_common.logging import setup_logging
    from mail_common.models.base import Base

    config = BaseConfig()
    setup_logging("auth-cli", level=config.mail_log_level)

    engine = create_engine(config.database_url)

    # Create tables if needed
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = create_session_factory(engine)

    # Ensure RBAC roles exist (needed for role assignment)
    async with session_factory() as session:
        try:
            await seed_rbac_data(session)
            await session.commit()
        except Exception:
            await session.rollback()
            raise

    # Create admin
    async with session_factory() as session:
        try:
            await cli_create_admin(email, password, session)
            await session.commit()
            print(f"Admin user created: {email}")  # noqa: T201
        except SystemExit:
            raise
        except Exception as exc:
            await session.rollback()
            print(f"Error creating admin: {exc}", file=sys.stderr)  # noqa: T201
            sys.exit(1)

    await engine.dispose()


def main() -> None:
    """Main entrypoint: parse args and dispatch to server or CLI mode."""
    if len(sys.argv) > 1 and sys.argv[1] == "create-admin":
        # CLI mode
        parser = argparse.ArgumentParser(
            prog="auth_service create-admin",
            description="Create an initial admin user for the mail server.",
        )
        parser.add_argument(
            "--email",
            required=True,
            help="Admin email address (e.g., admin@example.com)",
        )
        parser.add_argument(
            "--password",
            required=False,
            default=None,
            help="Admin password (prompted interactively if omitted)",
        )

        # Parse only the args after 'create-admin'
        args = parser.parse_args(sys.argv[2:])

        password = args.password
        if password is None:
            password = getpass.getpass("Enter admin password: ")
            if not password:
                print("Error: Password cannot be empty.", file=sys.stderr)  # noqa: T201
                sys.exit(1)

        asyncio.run(_run_create_admin(args.email, password))
    else:
        # Server mode
        _run_server()


main()
