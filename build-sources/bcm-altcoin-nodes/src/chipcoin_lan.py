"""Compatibility entry point for existing Chipcoin Compose packages."""

import asyncio

from miner_lan import main


if __name__ == "__main__":
    asyncio.run(main())
