"""Entry point: run with `python bot.py`."""
import asyncio
import logging
import os

from dotenv import load_dotenv

from core.bot import Boomer
from core.console import setup_logging


async def main():
    load_dotenv()
    token = os.getenv("DISCORD_TOKEN")
    if not token:
        raise RuntimeError("DISCORD_TOKEN is missing from .env")

    async with Boomer() as bot:
        await bot.start(token)


if __name__ == "__main__":
    setup_logging()
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass  # Ctrl+C is how the bot is stopped; asyncio.run has already closed it
    logging.getLogger("flipsy").info("Bot stopped")
