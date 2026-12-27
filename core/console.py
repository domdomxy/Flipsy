"""What the terminal shows: one aligned line per event, coloured by level where the terminal can."""
import logging
import sys

from discord.utils import stream_supports_colour

COLOURS = {logging.INFO: "\033[36m", logging.WARNING: "\033[33m",
           logging.ERROR: "\033[31m", logging.CRITICAL: "\033[41m"}
NAMES = {logging.WARNING: "WARN", logging.CRITICAL: "FATAL"}
DIM, RESET = "\033[2m", "\033[0m"


class ConsoleFormatter(logging.Formatter):
    def __init__(self, colour):
        super().__init__(datefmt="%H:%M:%S")
        self.colour = colour

    def paint(self, text, code):
        return f"{code}{text}{RESET}" if self.colour else text

    def format(self, record):
        clock = self.paint(self.formatTime(record, self.datefmt), DIM)
        level = self.paint(f"{NAMES.get(record.levelno, record.levelname):<5}", COLOURS.get(record.levelno, DIM))
        source = self.paint(f"{record.name.rsplit('.', 1)[-1][:10]:<10}", DIM)
        line = f"{clock}  {level}  {source}  {record.getMessage()}"
        if record.exc_info:
            line += "\n" + self.formatException(record.exc_info)
        return line


def setup_logging():
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(ConsoleFormatter(stream_supports_colour(sys.stdout)))
    logging.basicConfig(level=logging.INFO, handlers=[handler])
    # Libraries only speak up when something is wrong.
    for name in ("discord", "aiohttp", "yt_dlp"):
        logging.getLogger(name).setLevel(logging.WARNING)
