"""Per-server command prefixes, saved to a JSON file."""
import json
import logging
import os

from .config import DEFAULT_PREFIX, PREFIX_FILE

logger = logging.getLogger(__name__)


class PrefixStore:
    def __init__(self, path=PREFIX_FILE):
        self.path = path
        self._prefixes = self._load()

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
        # Written beside it first, then swapped in: a crash can't leave half a file.
        temporary = self.path.with_name(self.path.name + ".tmp")
        temporary.write_text(json.dumps(self._prefixes, indent=4), encoding="utf-8")
        os.replace(temporary, self.path)
