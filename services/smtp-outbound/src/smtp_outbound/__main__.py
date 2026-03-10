"""Entry point for ``python -m smtp_outbound``."""

from smtp_outbound.main import main

import asyncio

asyncio.run(main())
