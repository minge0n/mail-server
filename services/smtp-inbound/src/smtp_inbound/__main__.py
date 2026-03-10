"""Entry point for ``python -m smtp_inbound``."""

from smtp_inbound.main import main

import asyncio

asyncio.run(main())
