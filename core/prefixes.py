"""Per-server command prefixes, saved to a JSON file."""
import asyncio
import json
import logging
import os

import aiohttp

from .config import DEFAULT_PREFIX, PREFIX_FILE

logger = logging.getLogger(__name__)


class PrefixStore:
    def __init__(self, path=PREFIX_FILE):
        self.path = path
        self._prefixes = self._load()
        self._pushes = set()

    def _load(self):
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (json.JSONDecodeError, UnicodeDecodeError):
            # Keep the damaged file, so the next save can't wipe every server's prefix for good.
            damaged = self.path.with_name(self.path.stem + ".corrupt.json")
            os.replace(self.path, damaged)
            logger.warning(f"{self.path.name} was unreadable and has been kept as {damaged.name}.")
            return {}

    def get(self, guild):
        """Return the prefix for a server, or the default one in direct messages."""
        if guild is None:
            return DEFAULT_PREFIX
        return self._prefixes.get(str(guild.id), DEFAULT_PREFIX)

    def set(self, guild, prefix):
        self._prefixes[str(guild.id)] = prefix
        self._save()
        try:
            task = asyncio.get_running_loop().create_task(self._remote("HSET", "prefixes", str(guild.id), prefix))
        except RuntimeError:
            return  # no event loop, e.g. in tests
        self._pushes.add(task)
        task.add_done_callback(self._pushes.discard)

    def _save(self):
        # Written beside it first, then swapped in: a crash can't leave half a file.
        temporary = self.path.with_name(self.path.name + ".tmp")
        temporary.write_text(json.dumps(self._prefixes, indent=4), encoding="utf-8")
        os.replace(temporary, self.path)

    async def _remote(self, *command):
        """Run a command on the database shared with the website. None if unset or unreachable."""
        url = os.getenv("UPSTASH_REDIS_REST_URL")
        token = os.getenv("UPSTASH_REDIS_REST_TOKEN")
        if not url or not token:
            return None
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as session:
                async with session.post(url, json=list(command), headers={"Authorization": f"Bearer {token}"}) as response:
                    response.raise_for_status()
                    return (await response.json())["result"]
        except (aiohttp.ClientError, asyncio.TimeoutError) as error:
            logger.warning(f"Website database unreachable: {error}")
            return None

    async def sync_forever(self, seconds=30):
        while True:
            pairs = await self._remote("HGETALL", "prefixes")
            if pairs:
                changes = dict(zip(pairs[::2], pairs[1::2]))
                if any(self._prefixes.get(key) != value for key, value in changes.items()):
                    self._prefixes.update(changes)
                    self._save()
            await asyncio.sleep(seconds)
