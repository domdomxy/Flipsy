"""Entry point: run with `python bot.py`."""
import asyncio
import logging
import os

from dotenv import load_dotenv

from core.bot import Flipsy
from core.console import setup_logging


async def main():
    load_dotenv()
    token = os.getenv("DISCORD_TOKEN")
    if not token:
        raise RuntimeError("DISCORD_TOKEN is missing from .env")

    watcher = asyncio.create_task(watch_for_stalls())
    try:
        async with Flipsy() as bot:
            await bot.start(token)
    finally:
        watcher.cancel()


async def watch_for_stalls():
    """Warns when something freezes the bot, which makes buttons fail with "Unknown interaction"."""
    loop = asyncio.get_running_loop()
    while True:
        before = loop.time()
        await asyncio.sleep(0.5)
        late = loop.time() - before - 0.5
        if late > 1:
            logging.getLogger("flipsy").warning("The bot froze for %.1f seconds", late)


if __name__ == "__main__":
    setup_logging()
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass  # Ctrl+C is how the bot is stopped; asyncio.run has already closed it
    logging.getLogger("flipsy").info("Bot stopped")
