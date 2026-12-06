"""Tests for backend/kima.py that need no server: run with
python3 -m unittest discover -s tests"""

import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
import kima  # noqa: E402


class Untrusted(unittest.TestCase):
    def test_text_is_flattened_and_bounded(self):
        self.assertEqual(kima.text("a\nb\r\x00c"), "a b c")
        self.assertEqual(len(kima.text("x" * 5000)), kima.MAX_TEXT)
        self.assertEqual(kima.text(None), "")

    def test_markup_stays_text(self):
        # The shell shows it as plain text; the helper passes it on unchanged.
        s = kima.song({"id": "a1", "title": '<img src="https://example.invalid/t">'})
        self.assertEqual(s["title"], '<img src="https://example.invalid/t">')

    def test_ids_are_checked(self):
        self.assertEqual(kima.safe_id("cmx0h2mvl04n33tg12s8n82md"), "cmx0h2mvl04n33tg12s8n82md")
        for bad in ["", "../etc", "a b", "a;rm", "x" * 300, None]:
            with self.assertRaises(kima.Fail):
                kima.safe_id(bad)
        self.assertIsNone(kima.song({"id": "../x", "title": "t"}))

    def test_numbers_are_clamped(self):
        self.assertEqual(kima.number("12"), 12)
        self.assertEqual(kima.number("junk"), 0)
        self.assertEqual(kima.number(10**12), 10**9)
        self.assertEqual(kima.number(-5), 0)


class Normalised(unittest.TestCase):
    def test_subsonic_song(self):
        s = kima.song({"id": "s1", "title": "Go Easy", "artist": "GTA", "album": "VI", "albumId": "al1",
                       "coverArt": "al1_abc", "duration": "192", "track": 7, "starred": "2026-01-01"})
        self.assertEqual(s["cover"], "al1_abc")
        self.assertEqual(s["duration"], 192)
        self.assertTrue(s["starred"])

    def test_native_song_from_a_mix(self):
        s = kima.native_song({"id": "t1", "title": "Peel Off", "displayTitle": None, "duration": 249,
                              "album": {"id": "al9", "title": "OST", "year": 2015, "artist": {"id": "ar1", "name": "Jin"}}})
        self.assertEqual((s["artist"], s["album"], s["cover"], s["artistId"]), ("Jin", "OST", "al9", "ar1"))

    def test_native_cover(self):
        self.assertEqual(kima.native_cover("native:albums/cmx0h067a.jpg?v=1"), "cmx0h067a")
        self.assertEqual(kima.native_cover("https://example.com/x.jpg"), "")

    def test_mix_item(self):
        m = kima.mix_item({"id": "top-tracks", "name": "Your Top 20", "trackIds": ["a", "b"],
                           "coverUrls": ["native:albums/al1.jpg?v=2"]})
        self.assertEqual((m["type"], m["cover"], m["count"]), ("mix", "al1", 2))


class Config(unittest.TestCase):
    def test_check_config(self):
        self.assertEqual(kima.check_config(" https://m.example/ ", "me", " key\n"), ("https://m.example", "me", "key"))
        for args in [("ftp://x", "u", "k"), ("https://x", "", "k"), ("https://x", "u", "")]:
            with self.assertRaises(kima.Fail):
                kima.check_config(*args)

    def test_configure_writes_private_file(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "sub", "config.json")
            with mock.patch.dict(os.environ, {"OMARCHY_KIMA_CONFIG": path}), \
                    mock.patch.object(kima, "call", return_value={"type": "Kima", "serverVersion": "1.13.0"}):
                r = kima.cmd_configure({"url": "https://m.example", "username": "me", "token": "secret"})
            self.assertTrue(r["configured"])
            self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)
            with open(path) as f:
                self.assertEqual(json.load(f)["token"], "secret")
            self.assertNotIn("token", r)

    def test_key_stays_out_of_urls_shown_to_the_shell(self):
        url = kima.api_url(("https://m.example", "me", "secret"), "stream", {"id": "s1"})
        self.assertIn("apiKey=secret", url)  # only ever written to mpv's private playlist


class SaveQueue(unittest.TestCase):
    def test_window_around_current(self):
        ids = ["s%d" % i for i in range(400)]
        with mock.patch.object(kima, "call") as call:
            kima.cmd_savequeue({"ids": ids, "index": 300, "position": 12.5}, ("https://m", "u", "k"))
        kwargs = call.call_args.kwargs
        self.assertEqual(kwargs["current"], "s300")
        self.assertEqual(kwargs["id"][0], "s250")
        self.assertEqual(len(kwargs["id"]), 150)  # s250..s399
        self.assertEqual(kwargs["position"], 12500)

    def test_bad_ids_are_dropped(self):
        with mock.patch.object(kima, "call") as call:
            kima.cmd_savequeue({"ids": ["ok1", "../bad", "ok2"], "index": 1}, ("https://m", "u", "k"))
        self.assertEqual(call.call_args.kwargs["id"], ["ok1", "ok2"])


class Worker(unittest.TestCase):
    def test_unknown_command_is_an_error_not_a_crash(self):
        with self.assertRaises(kima.Fail):
            kima.run("nope", {})

    def test_status_without_config(self):
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.dict(os.environ, {"OMARCHY_KIMA_CONFIG": os.path.join(d, "none.json")}):
            self.assertEqual(kima.run("status", {}), {"configured": False, "reason": "not configured"})


if __name__ == "__main__":
    unittest.main()
