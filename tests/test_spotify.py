import json
import unittest

from commands.music.spotify import SpotifyError, is_spotify, parse_link, parse_page


def page(entity):
    data = {"props": {"pageProps": {"state": {"data": {"entity": entity}}}}}
    return f'<script id="__NEXT_DATA__" type="application/json">{json.dumps(data)}</script>'


class SpotifyTests(unittest.TestCase):
    def test_links(self):
        for link in ("https://open.spotify.com/track/abc123?si=x",
                     "<https://open.spotify.com/intl-fr/track/abc123>",
                     "spotify:track:abc123"):
            self.assertTrue(is_spotify(link))
            self.assertEqual(parse_link(link), ("track", "abc123"))
        self.assertFalse(is_spotify("https://youtu.be/abc"))
        with self.assertRaises(SpotifyError):
            parse_link("https://open.spotify.com/artist/abc123")

    def test_track(self):
        html = page({"name": "Song", "artists": [{"name": "A"}, {"name": "B"}], "duration": 61500})
        _, songs = parse_page(html, "track", "abc")
        self.assertEqual((songs[0]["artists"], songs[0]["duration"]), ("A, B", 61))

    def test_playlist(self):
        html = page({"name": "Mix", "trackList": [
            {"title": "One", "subtitle": "A,\u00a0B", "duration": 2000, "uri": "spotify:track:1"},
            {"title": "Talk", "uri": "spotify:episode:2"}]})
        name, songs = parse_page(html, "playlist", "abc")
        self.assertEqual((name, len(songs), songs[0]["artists"]), ("Mix", 1, "A, B"))

    def test_unreadable_page(self):
        with self.assertRaises(SpotifyError):
            parse_page("<html></html>", "playlist", "abc")
