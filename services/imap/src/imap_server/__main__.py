"""Entry point for ``python -m imap_server``."""

from imap_server.main import main

import asyncio

asyncio.run(main())
