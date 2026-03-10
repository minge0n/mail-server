"""Entry point for ``python -m filter_service``."""

from filter_service.main import main

import asyncio

asyncio.run(main())
