"""Turning text into audio with Microsoft Edge's free voices (edge-tts)."""
import re

import edge_tts

LINK = re.compile(r"https?://\S+")
CUSTOM_EMOJI = re.compile(r"<a?:(\w+):\d+>")

_voices = []  # cached voice names, filled on first use
_details = []  # the same voices with their language and gender


def clean(text, max_length):
    """Make a message pleasant to hear and cut it to the allowed length."""
    text = LINK.sub("link", text)
    text = CUSTOM_EMOJI.sub(r"\1", text)
    return " ".join(text.split())[:max_length]


async def voice_details():
    """Every voice as {name, person, gender, language, region}, such as Hedi, Arabic, Tunisia."""
    if not _details:
        for voice in sorted(await edge_tts.list_voices(), key=lambda v: v["ShortName"]):
            place = voice["FriendlyName"].rsplit(" - ", 1)[-1]
            language, _, region = place.partition(" (")
            person = voice["ShortName"].split("-")[-1].replace("Neural", "").replace("Multilingual", " (multilingual)")
            _details.append({"name": voice["ShortName"], "person": person, "gender": voice["Gender"],
                             "language": language, "region": region.rstrip(")")})
    return _details


async def voice_names():
    """Every available voice, such as en-US-GuyNeural or ar-TN-HediNeural."""
    if not _voices:
        _voices.extend(voice["name"] for voice in await voice_details())
    return _voices


def find_language(voices, query):
    """The language name for "ar", "ar-TN", "arabic" or "Tunisia", or None."""
    query = query.strip().lower()
    for voice in voices:
        code = voice["name"].lower()
        if query in (voice["language"].lower(), voice["region"].lower()) or code.startswith(query + "-"):
            return voice["language"]
    return None


async def synthesize(text, voice, speed, pitch, path):
    speaker = edge_tts.Communicate(text, voice, rate=f"{speed:+d}%", pitch=f"{pitch:+d}Hz")
    await speaker.save(path)
