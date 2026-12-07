"""Tests for backend/kima.py that need no server: run with
python3 -m unittest discover -s tests"""

import json
import os
import subprocess
import sys
import tempfile
import threading
import time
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


class Redirects(unittest.TestCase):
    """The key is in a header and the query: it must not follow a redirect
    to another host (a login proxy)."""

    def serve(self, handler):
        import http.server
        srv = http.server.HTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)  # cleanups run last first: after shutdown
        self.addCleanup(srv.shutdown)
        return "http://127.0.0.1:%d" % srv.server_port

    def test_other_host_is_refused_same_host_is_followed(self):
        import http.server
        seen = []

        class Other(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append(self.headers.get("X-API-Key"))
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"{}")

            def log_message(self, *a):
                pass

        other = self.serve(Other)

        class Kima(Other):
            def do_GET(self):
                if self.path.startswith("/away"):
                    self.send_response(302)
                    self.send_header("Location", other + "/login?redirect_url=" + self.path)
                    self.end_headers()
                elif self.path.startswith("/here"):
                    self.send_response(302)
                    self.send_header("Location", "/ok")
                    self.end_headers()
                else:
                    super().do_GET()

        kima_url = self.serve(Kima)
        with self.assertRaises(kima.Fail):
            kima.fetch(kima_url + "/away?apiKey=secret", 100, {"X-API-Key": "secret"})
        self.assertEqual(seen, [])
        data, _ = kima.fetch(kima_url + "/here", 100, {"X-API-Key": "secret"})
        self.assertEqual(data, b"{}")


class Player(unittest.TestCase):
    def test_two_quick_plays_start_one_mpv_and_reap_it(self):
        started = []
        real_popen = subprocess.Popen
        song = {"type": "song", "id": "s1", "title": "T", "artist": "A", "duration": 1}
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.dict(os.environ, {"XDG_RUNTIME_DIR": d}), \
                mock.patch.object(kima, "mpv_alive", side_effect=lambda: threading.Event().wait(0.05) or bool(started)), \
                mock.patch.object(kima, "mpv_command"), \
                mock.patch.object(kima.subprocess, "Popen", side_effect=lambda *a, **k: started.append(real_popen(["true"])) or started[-1]):
            threads = [threading.Thread(target=kima.start_queue, args=(("https://m", "u", "k"), [song], 0))
                       for _ in range(4)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
        self.assertEqual(len(started), 1)
        deadline = time.monotonic() + 5
        while started[0].returncode is None and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertIsNotNone(started[0].returncode)  # waited on: no zombie left

    def test_artist_songs_keep_album_order(self):
        def call(_cfg, endpoint, **p):
            if endpoint == "getArtist":
                return {"artist": {"id": "ar", "name": "X", "album": [
                    {"id": "old", "name": "Old", "year": 1990}, {"id": "new", "name": "New", "year": 2020}]}}
            return {"album": {"song": [{"id": p["id"] + "1", "title": "a"}, {"id": p["id"] + "2", "title": "b"}]}}

        with mock.patch.object(kima, "call", side_effect=call):
            r = kima.cmd_artistsongs({"id": "ar"}, ("https://m", "u", "k"))
        self.assertEqual([s["id"] for s in r["songs"]], ["new1", "new2", "old1", "old2"])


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
