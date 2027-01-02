"""Picture backgrounds: public-domain images from Wikimedia Commons, downloaded once."""
import asyncio
import logging
import time
from io import BytesIO
from urllib.parse import quote

import aiohttp
from PIL import Image

from core.config import ROOT

logger = logging.getLogger(__name__)

FOLDER = ROOT / "assets" / "backgrounds"
AGENT = {"User-Agent": "FlipsyBot/1.0 (https://github.com/domdomxy/Flipsy)"}  # Wikimedia requires one
RETRY = 600  # seconds to wait after a failed download

# key: (file name on Commons, which part to keep when cropping: 0 top, 0.5 middle, 1 bottom)
PICTURES = {
    "cliffs": ("NASA’s Webb Reveals Cosmic Cliffs, Glittering Landscape of Star Birth.jpg", 0.5),
    "pillars": ("Pillars of creation 2014 HST WFC3-UVIS full-res denoised.jpg", 0.4),
    "earthrise": ("NASA-Apollo8-Dec24-Earthrise.jpg", 0.5),
    "wave": ("Great Wave off Kanagawa2.jpg", 0.5),
    "fuji": ("Red Fuji southern wind clear morning.jpg", 0.5),
    "starry": ("Van Gogh - Starry Night - Google Art Project.jpg", 0.3),
    "ramen": ("The Japanese-style Chinese noodle RAMEN of the restaurant RAIRAIKEN at Yutenji Tokyo.jpg", 0.5),
    "jiro": ("Ramen Jump 002.jpg", 0.5),
    "aurora": ("Polarlicht 2.jpg", 0.5),
    "lilies": ("Claude Monet - Water Lilies - 1906, Ryerson.jpg", 0.5),
    "bluemarble": ("The Earth seen from Apollo 17.jpg", 0.5),
    "spiral": ("NGC 4414 (NASA-med).jpg", 0.5),
    "wanderer": ("Caspar David Friedrich - Wanderer above the sea of fog.jpg", 0.3),
    "sunrise": ("Monet - Impression, Sunrise.jpg", 0.5),
    "cypresses": ("Wheat-Field-with-Cypresses-(1889)-Vincent-van-Gogh-Met.jpg", 0.5),
    "deepfield": ("Hubble ultra deep field high rez edit1.jpg", 0.5),
}
_failed = {}  # key -> when the download last failed
GEAR = {}  # (category, key): staff art replacing a built-in tool or weapon
CUSTOM = {}  # staff uploads already on disk: key -> version, filled by custom_items.load


def focus(key):
    """Which part of the picture to keep when cropping. Uploads were already cropped."""
    return PICTURES.get(key, ("", 0.5))[1]


def _name(key):
    return quote(PICTURES[key][0].replace(" ", "_"))


def page_url(key):
    """Where people can look at the whole picture."""
    return f"https://commons.wikimedia.org/wiki/File:{_name(key)}"


def path(key):
    return FOLDER / f"{key}.jpg"


def _save(data, target):
    FOLDER.mkdir(parents=True, exist_ok=True)
    part = target.with_suffix(".part")
    Image.open(BytesIO(data)).convert("RGB").save(part, "JPEG", quality=92)
    part.replace(target)  # never leave half a picture behind


async def ensure(*keys):
    """Download any of these pictures that are missing. A failure leaves a plain background."""
    missing = [k for k in set(keys)
               if k in PICTURES and not path(k).exists() and time.monotonic() - _failed.get(k, -RETRY) >= RETRY]
    if not missing:
        return
    async with aiohttp.ClientSession(headers=AGENT, timeout=aiohttp.ClientTimeout(total=15)) as session:
        for key in missing:
            url = f"https://commons.wikimedia.org/wiki/Special:FilePath/{_name(key)}?width=1280"
            try:
                async with session.get(url) as response:
                    response.raise_for_status()
                    data = await response.read()
                await asyncio.to_thread(_save, data, path(key))
            except Exception as error:
                _failed[key] = time.monotonic()
                logger.warning(f"Could not download the background {key}: {type(error).__name__}: {error}")
