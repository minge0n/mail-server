"""Entry point for ``python -m admin_api``.

If a CLI sub-command is provided (hash-password, check-dns, etc.), delegates
to the CLI handler.  Otherwise, starts the Admin API HTTP server.
"""

import sys


def main() -> None:
    """Route to CLI or HTTP server based on arguments."""
    # If argv contains a known CLI sub-command, delegate to cli.main()
    from admin_api.cli import COMMAND_MAP

    if len(sys.argv) > 1 and sys.argv[1] in COMMAND_MAP:
        from admin_api.cli import main as cli_main

        cli_main()
    else:
        import uvicorn

        uvicorn.run(
            "admin_api.main:app",
            host="0.0.0.0",
            port=8080,
            log_level="info",
        )


if __name__ == "__main__":
    main()
