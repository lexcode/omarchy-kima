#!/usr/bin/env python3
"""Kima helper for the lexcode.kima Omarchy plugin.

The only part of the plugin that talks to the Kima server. Standard library
only, no packages to install.

Two ways to run it:

  kima.py serve            a worker for the shell: one JSON request per line on
                           stdin, one JSON reply per line on stdout, answered on
                           a small thread pool. It exits after a few idle
                           minutes; the shell starts it again when needed.
  kima.py <cmd> [json]     one request from a terminal, for debugging:
                           kima.py search '{"q": "love"}'

Request:  {"id": 7, "cmd": "search", "args": {"q": "love"}}
Reply:    {"id": 7, "ok": true, "result": {...}}  or  {"id": 7, "ok": false, "error": "..."}

Two server APIs are used, both with the same Kima API key:
  /rest/*.view  the OpenSubsonic API (u + apiKey), for nearly everything
  /api/*        Kima's own API (X-API-Key header), for mixes, moods and
                Discover Weekly, which Subsonic has no words for

Config (mode 600, outside the plugin folder so the key never lands in it):
  ~/.config/omarchy-kima/config.json
  {"url": "https://music.example.com", "username": "<Kima user>", "token": "<API key>"}

Playback runs in mpv, started here and then driven by the shell over mpv's
JSON IPC socket. Stream URLs carry the key, so they only ever go to mpv in a
private playlist file or over the private socket, never on a command line.
"""

import json
import os
import random
import re
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

CLIENT = "omarchy-kima"
API_VERSION = "1.16.1"
TIMEOUT = 12
MAX_RESPONSE = 8 * 1024 * 1024
MAX_COVER = 6 * 1024 * 1024
MAX_QUEUE = 500
MAX_TEXT = 300
IDLE_EXIT = 180
SAFE_ID = re.compile(r"^[A-Za-z0-9_.:-]{1,160}$")


def config_path():
    return os.environ.get(
        "OMARCHY_KIMA_CONFIG",
        os.path.join(os.path.expanduser("~"), ".config", "omarchy-kima", "config.json"),
    )


def runtime_dir():
    return os.path.join(os.environ.get("XDG_RUNTIME_DIR") or "/tmp", "omarchy-kima")


def cache_dir():
    base = os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache")
    return os.path.join(base, "omarchy-kima")


def socket_path():
    return os.path.join(runtime_dir(), "mpv.sock")


class Fail(Exception):
    pass


# --- untrusted data --------------------------------------------------------


def text(value, limit=MAX_TEXT):
    """Bound and flatten any server string before it reaches the shell."""
    s = "" if value is None else str(value)
    s = s.replace("\r", " ").replace("\n", " ").replace("\x00", "")
    return s[:limit]


def safe_id(value):
    s = str(value or "")
    if not SAFE_ID.match(s):
        raise Fail("bad id")
    return s


def maybe_id(value):
    try:
        return safe_id(value) if value else ""
    except Fail:
        return ""


def number(value, low=0, high=10**9):
    try:
        return max(low, min(int(value or 0), high))
    except (TypeError, ValueError):
        return low


def as_list(value):
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def native_cover(url):
    """Kima's own API names covers "native:albums/<albumId>.jpg?v=..."; the
    Subsonic getCoverArt endpoint takes the album id."""
    m = re.match(r"^native:albums/([A-Za-z0-9_-]{1,128})\.", str(url or ""))
    return m.group(1) if m else ""


# --- normalised items --------------------------------------------------------
# Every item the shell sees has a type, an id, a title and a subtitle, plus
# what its kind needs. Songs carry what the queue and the Now view show.


def song(entry):
    if not isinstance(entry, dict):
        return None
    sid = maybe_id(entry.get("id"))
    if not sid:
        return None
    return {
        "type": "song",
        "id": sid,
        "title": text(entry.get("title")) or "Unknown title",
        "artist": text(entry.get("artist") or entry.get("displayArtist")),
        "artistId": maybe_id(entry.get("artistId")),
        "album": text(entry.get("album")),
        "albumId": maybe_id(entry.get("albumId") or entry.get("parent")),
        "cover": maybe_id(entry.get("coverArt") or entry.get("albumId")),
        "duration": number(entry.get("duration"), 0, 24 * 3600),
        "track": number(entry.get("track"), 0, 9999),
        "year": number(entry.get("year"), 0, 9999),
        "starred": bool(entry.get("starred")),
    }


def native_song(entry):
    """A track from Kima's own API (mixes, moods, Discover Weekly)."""
    if not isinstance(entry, dict):
        return None
    sid = maybe_id(entry.get("id"))
    if not sid:
        return None
    album = entry.get("album") if isinstance(entry.get("album"), dict) else {}
    artist = entry.get("artist") if isinstance(entry.get("artist"), dict) else {}
    if not artist and isinstance(album.get("artist"), dict):
        artist = album["artist"]
    album_id = maybe_id(album.get("id") or entry.get("albumId"))
    return {
        "type": "song",
        "id": sid,
        "title": text(entry.get("displayTitle") or entry.get("title")) or "Unknown title",
        "artist": text(artist.get("displayName") or artist.get("name") or entry.get("artistName")),
        "artistId": maybe_id(artist.get("id") or album.get("artistId")),
        "album": text(album.get("title") or entry.get("albumTitle")),
        "albumId": album_id,
        "cover": album_id,
        "duration": number(entry.get("duration"), 0, 24 * 3600),
        "track": number(entry.get("trackNo"), 0, 9999),
        "year": number(album.get("year"), 0, 9999),
        "starred": False,
    }


def songs(entries, maker=song):
    result = []
    for e in as_list(entries):
        s = maker(e)
        if s:
            result.append(s)
        if len(result) >= MAX_QUEUE:
            break
    return result


def album(entry):
    if not isinstance(entry, dict):
        return None
    aid = maybe_id(entry.get("id"))
    if not aid:
        return None
    return {
        "type": "album",
        "id": aid,
        "title": text(entry.get("name") or entry.get("title") or entry.get("album")) or "Untitled",
        "artist": text(entry.get("artist")),
        "artistId": maybe_id(entry.get("artistId")),
        "cover": maybe_id(entry.get("coverArt")) or aid,
        "year": number(entry.get("year"), 0, 9999),
        "count": number(entry.get("songCount")),
        "duration": number(entry.get("duration")),
        "starred": bool(entry.get("starred")),
    }


def artist(entry):
    if not isinstance(entry, dict):
        return None
    aid = maybe_id(entry.get("id"))
    if not aid:
        return None
    return {
        "type": "artist",
        "id": aid,
        "title": text(entry.get("name")) or "Unknown artist",
        "cover": maybe_id(entry.get("coverArt")),
        "count": number(entry.get("albumCount")),
        "starred": bool(entry.get("starred")),
    }


def playlist(entry):
    if not isinstance(entry, dict):
        return None
    pid = maybe_id(entry.get("id"))
    if not pid:
        return None
    return {
        "type": "playlist",
        "id": pid,
        "title": text(entry.get("name")) or "Untitled",
        "subtitle": text(entry.get("comment")),
        "cover": maybe_id(entry.get("coverArt")),
        "count": number(entry.get("songCount")),
        "duration": number(entry.get("duration")),
    }


def items(entries, maker, limit=500):
    result = []
    for e in as_list(entries):
        it = maker(e)
        if it:
            result.append(it)
        if len(result) >= limit:
            break
    return result


# --- the server --------------------------------------------------------------


def load_config():
    try:
        with open(config_path(), encoding="utf-8") as f:
            cfg = json.load(f)
    except FileNotFoundError:
        raise Fail("not configured")
    except (OSError, ValueError):
        raise Fail("bad config")
    if not isinstance(cfg, dict):
        raise Fail("bad config")
    return check_config(cfg.get("url"), cfg.get("username"), cfg.get("token"))


def check_config(url, username, token):
    url = str(url or "").strip().rstrip("/")
    # Stripped: a key pasted from the web app often carries a newline.
    token = str(token or "").strip()
    username = str(username or "").strip()
    if not url.startswith(("https://", "http://")) or not token or not username:
        raise Fail("not configured")
    if len(url) > 300 or len(token) > 300 or len(username) > 120:
        raise Fail("bad config")
    return url, username, token


def api_url(cfg, endpoint, params=None):
    url, username, token = cfg
    query = [("u", username), ("apiKey", token), ("v", API_VERSION), ("c", CLIENT), ("f", "json")]
    for k, v in (params or {}).items():
        if v is None:
            continue
        for one in v if isinstance(v, (list, tuple)) else [v]:
            query.append((k, str(one)))
    return "%s/rest/%s.view?%s" % (url, endpoint, urllib.parse.urlencode(query))


class SameServer(urllib.request.HTTPRedirectHandler):
    """urllib copies headers (the API key) to wherever a redirect points, and
    the key is in the query too: follow redirects only on the same server."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        old, new = urllib.parse.urlsplit(req.full_url), urllib.parse.urlsplit(newurl)
        if (old.scheme, old.netloc) != (new.scheme, new.netloc):
            raise Fail("server redirected elsewhere (login proxy?)")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


OPENER = urllib.request.build_opener(SameServer)


def fetch(url, limit, headers=None):
    hdrs = {"User-Agent": CLIENT}
    hdrs.update(headers or {})
    req = urllib.request.Request(url, headers=hdrs)
    try:
        with OPENER.open(req, timeout=TIMEOUT) as resp:
            data = resp.read(limit + 1)
            ctype = resp.headers.get("Content-Type", "")
    except urllib.error.HTTPError as e:
        raise Fail("auth failed" if e.code in (401, 403) else "server error %d" % e.code)
    except (urllib.error.URLError, OSError, TimeoutError):
        raise Fail("unreachable")
    if len(data) > limit:
        raise Fail("response too large")
    return data, ctype


def call(cfg, endpoint, **params):
    data, _ = fetch(api_url(cfg, endpoint, params), MAX_RESPONSE)
    try:
        body = json.loads(data.decode("utf-8"))["subsonic-response"]
    except (ValueError, KeyError, TypeError, UnicodeDecodeError):
        raise Fail("not a Subsonic server")
    if body.get("status") != "ok":
        err = body.get("error") or {}
        if err.get("code") in (40, 41, 42, 43, 44):
            raise Fail("auth failed")
        if err.get("code") == 70:
            raise Fail("not found")
        raise Fail(text(err.get("message") or "server refused", 120))
    return body


def native(cfg, path):
    """GET on Kima's own API; None when this server does not offer it."""
    url = cfg[0] + "/api/" + path
    try:
        data, _ = fetch(url, MAX_RESPONSE, {"X-API-Key": cfg[2], "Accept": "application/json"})
    except Fail as e:
        if str(e).startswith("server error 4"):
            return None
        raise
    try:
        return json.loads(data.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None


# --- mpv ---------------------------------------------------------------------


def mpv_command(command, timeout=2.0):
    """Send one command to the running mpv; None when no mpv answers."""
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(timeout)
    try:
        s.connect(socket_path())
        s.sendall((json.dumps({"command": command, "request_id": 1}) + "\n").encode())
        buf = b""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            chunk = s.recv(65536)
            if not chunk:
                break
            buf += chunk
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                try:
                    msg = json.loads(line)
                except ValueError:
                    continue
                if msg.get("request_id") == 1:
                    return msg
        return None
    except OSError:
        return None
    finally:
        s.close()


def mpv_alive():
    return os.path.exists(socket_path()) and mpv_command(["get_property", "pid"], 0.5) is not None


def write_private(path, content, binary=False):
    tmp = "%s.%d.tmp" % (path, threading.get_ident())
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb" if binary else "w", **({} if binary else {"encoding": "utf-8"})) as f:
        f.write(content)
    os.replace(tmp, path)


def private_dir(path):
    os.makedirs(path, mode=0o700, exist_ok=True)
    os.chmod(path, 0o700)


def entry_line(s):
    title = "%s - %s" % (s["artist"], s["title"]) if s.get("artist") else s["title"]
    return "#EXTINF:%d,%s" % (s.get("duration") or -1, title.replace(",", " "))


# Requests run on several threads: one play/enqueue at a time, or two quick
# plays each start an mpv, or leave the queue file and mpv disagreeing.
PLAYER_LOCK = threading.RLock()


def persist_queue(queue):
    with PLAYER_LOCK:
        private_dir(runtime_dir())
        write_private(os.path.join(runtime_dir(), "queue.json"), json.dumps({"queue": queue}))


def start_queue(cfg, queue, index):
    with PLAYER_LOCK:
        _start_queue(cfg, queue, index)


def _start_queue(cfg, queue, index):
    if not queue:
        raise Fail("nothing to play")
    index = max(0, min(index, len(queue) - 1))
    private_dir(runtime_dir())
    playlist_file = os.path.join(runtime_dir(), "queue.m3u")
    lines = ["#EXTM3U"]
    for s in queue:
        lines.append(entry_line(s))
        lines.append(api_url(cfg, "stream", {"id": s["id"]}))
    write_private(playlist_file, "\n".join(lines) + "\n")
    persist_queue(queue)

    if mpv_alive():
        mpv_command(["loadlist", playlist_file, "replace"])
        mpv_command(["playlist-play-index", index])
        mpv_command(["set_property", "pause", False])
        return

    try:
        os.unlink(socket_path())
    except FileNotFoundError:
        pass
    proc = subprocess.Popen(
        [
            "mpv",
            "--no-video",
            "--audio-display=no",
            "--no-terminal",
            "--idle=no",
            "--ytdl=no",
            "--load-unsafe-playlists=no",
            "--title=Kima",
            "--input-ipc-server=" + socket_path(),
            "--playlist-start=%d" % index,
            "--playlist=" + playlist_file,
        ],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,  # keeps playing through a shell reload
        close_fds=True,
    )
    # reaps mpv when it exits, or it stays a zombie until this helper does
    threading.Thread(target=proc.wait, daemon=True).start()
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        if mpv_alive():
            return
        time.sleep(0.1)
    raise Fail("mpv did not start")


# --- commands ----------------------------------------------------------------


def cmd_status(_args):
    try:
        url, username, _ = load_config()
    except Fail as e:
        return {"configured": False, "reason": str(e)}
    return {"configured": True, "url": url, "username": username}


def cmd_configure(args):
    cfg = check_config(args.get("url"), args.get("username"), args.get("token"))
    body = call(cfg, "ping")
    path = config_path()
    private_dir(os.path.dirname(path))
    write_private(path, json.dumps({"url": cfg[0], "username": cfg[1], "token": cfg[2]}, indent=2) + "\n")
    return {"configured": True, "url": cfg[0], "username": cfg[1], "server": text(body.get("type"), 40),
            "version": text(body.get("serverVersion"), 40)}


def cmd_ping(_args, cfg):
    body = call(cfg, "ping")
    return {"server": text(body.get("type"), 40), "version": text(body.get("serverVersion"), 40)}


def cmd_search(args, cfg):
    q = text(args.get("q"), 120).strip()
    if not q:
        return {"artists": [], "albums": [], "songs": []}
    r = call(cfg, "search3", query=q, artistCount=8, albumCount=12, songCount=40).get("searchResult3") or {}
    return {
        "artists": items(r.get("artist"), artist, 8),
        "albums": items(r.get("album"), album, 12),
        "songs": songs(r.get("song"))[:40],
    }


def album_list(cfg, kind, size=30, offset=0, **extra):
    r = call(cfg, "getAlbumList2", type=kind, size=size, offset=offset, **extra)
    return items((r.get("albumList2") or {}).get("album"), album, size)


def cmd_library(args, cfg):
    kind = args.get("kind")
    offset = number(args.get("offset"), 0, 100000)
    if kind == "playlists":
        r = call(cfg, "getPlaylists")
        return {"items": items((r.get("playlists") or {}).get("playlist"), playlist, 300)}
    if kind == "liked":
        r = call(cfg, "getStarred2").get("starred2") or {}
        return {"items": songs(r.get("song")), "albums": items(r.get("album"), album, 200),
                "artists": items(r.get("artist"), artist, 200)}
    if kind == "albums":
        page = album_list(cfg, "alphabeticalByName", 100, offset)
        return {"items": page, "more": len(page) == 100}
    if kind == "recent":
        return {"items": album_list(cfg, "recent", 50)}
    if kind == "artists":
        r = call(cfg, "getArtists").get("artists") or {}
        found = []
        for idx in as_list(r.get("index")):
            if isinstance(idx, dict):
                found.extend(items(idx.get("artist"), artist, 5000))
            if len(found) >= 5000:
                break
        return {"items": found[:5000]}
    raise Fail("unknown library list")


def cmd_album(args, cfg):
    r = call(cfg, "getAlbum", id=safe_id(args.get("id"))).get("album") or {}
    head = album(r) or {"type": "album", "id": args.get("id"), "title": "Album"}
    return {"item": head, "songs": songs(r.get("song"))}


def cmd_artist(args, cfg):
    r = call(cfg, "getArtist", id=safe_id(args.get("id"))).get("artist") or {}
    head = artist(r) or {"type": "artist", "id": args.get("id"), "title": "Artist"}
    albums = items(r.get("album"), album, 300)
    albums.sort(key=lambda a: -(a.get("year") or 0))
    top = []
    if head.get("title"):
        try:
            t = call(cfg, "getTopSongs", artist=head["title"], count=10).get("topSongs") or {}
            top = songs(t.get("song"))[:10]
        except Fail:
            top = []
    return {"item": head, "songs": top, "albums": albums}


def cmd_artistsongs(args, cfg):
    """Every song of an artist's albums, newest album first: what Play on an
    artist plays."""
    r = call(cfg, "getArtist", id=safe_id(args.get("id"))).get("artist") or {}
    albums = items(r.get("album"), album, 60)
    albums.sort(key=lambda a: -(a.get("year") or 0))

    def album_songs(a):
        try:
            return songs((call(cfg, "getAlbum", id=a["id"]).get("album") or {}).get("song"))
        except Fail:
            return []

    found = []
    with ThreadPoolExecutor(6) as pool:
        for part in pool.map(album_songs, albums):
            found.extend(part)
    return {"item": artist(r), "songs": found[:MAX_QUEUE]}


def cmd_playlist(args, cfg):
    r = call(cfg, "getPlaylist", id=safe_id(args.get("id"))).get("playlist") or {}
    head = playlist(r) or {"type": "playlist", "id": args.get("id"), "title": "Playlist"}
    return {"item": head, "songs": songs(r.get("entry"))}


def mix_item(m):
    if not isinstance(m, dict):
        return None
    mid = maybe_id(m.get("id"))
    if not mid:
        return None
    covers = [native_cover(u) for u in as_list(m.get("coverUrls"))]
    covers = [c for c in covers if c]
    return {
        "type": "mix",
        "id": mid,
        "title": text(m.get("name")) or "Mix",
        "subtitle": text(m.get("description")),
        "cover": covers[0] if covers else "",
        "count": number(m.get("trackCount") or len(as_list(m.get("trackIds")))),
    }


def cmd_mix(args, cfg):
    mid = safe_id(args.get("id"))
    d = native(cfg, "mixes/" + urllib.parse.quote(mid, safe=""))
    if not isinstance(d, dict):
        raise Fail("not found")
    head = mix_item(d) or {"type": "mix", "id": mid, "title": "Mix"}
    return {"item": head, "songs": songs(d.get("tracks"), native_song)}


def cmd_mood(args, cfg):
    mood = str(args.get("id") or "")
    if not re.match(r"^[a-z_-]{1,40}$", mood):
        raise Fail("bad id")
    d = native(cfg, "mixes/mood/buckets/" + mood)
    if not isinstance(d, dict):
        raise Fail("not enough analysed songs for this mood yet")
    head = {"type": "mood", "id": mood, "title": text(d.get("name")) or mood.title(),
            "subtitle": text(d.get("description"))}
    return {"item": head, "songs": songs(d.get("tracks"), native_song)}


def cmd_genre(args, cfg):
    name = text(args.get("id"), 120).strip()
    if not name:
        raise Fail("bad id")
    s = call(cfg, "getSongsByGenre", genre=name, count=200).get("songsByGenre") or {}
    albums = album_list(cfg, "byGenre", 60, 0, genre=name)
    return {"item": {"type": "genre", "id": name, "title": name}, "songs": songs(s.get("song")), "albums": albums}


def cmd_discover(_args, cfg):
    d = native(cfg, "discover/current")
    tracks = songs(d.get("tracks"), native_song) if isinstance(d, dict) else []
    return {"item": {"type": "discover", "id": "weekly", "title": "Discover Weekly"}, "songs": tracks}


def cmd_radio(args, cfg):
    """Songs like this one, the song first: what the web calls a radio."""
    sid = safe_id(args.get("id"))
    r = call(cfg, "getSimilarSongs", id=sid, count=60).get("similarSongs") or {}
    found = songs(r.get("song"))
    seed = args.get("seed") if isinstance(args.get("seed"), dict) else None
    seed = song(dict(seed, coverArt=seed.get("cover"))) if seed else None
    if seed:
        found = [seed] + [s for s in found if s["id"] != sid]
    return {"item": {"type": "radio", "id": sid, "title": "Radio"}, "songs": found}


def cmd_shuffle(_args, cfg):
    r = call(cfg, "getRandomSongs", size=150).get("randomSongs") or {}
    return {"songs": songs(r.get("song"))}


def section(key, entries):
    return {"key": key, "items": entries} if entries else None


def soft(fn):
    """A home or explore shelf that fails is left out, not the whole page."""
    try:
        return fn()
    except Fail:
        return []


def cmd_home(_args, cfg):
    mixes = soft(lambda: [m for m in (mix_item(x) for x in as_list(native(cfg, "mixes"))) if m])
    shelves = [
        section("mixes", mixes[:12]),
        section("recent", soft(lambda: album_list(cfg, "recent", 12))),
        section("newest", soft(lambda: album_list(cfg, "newest", 12))),
        section("frequent", soft(lambda: album_list(cfg, "frequent", 12))),
    ]
    return {"sections": [s for s in shelves if s]}


def cmd_explore(_args, cfg):
    def moods():
        found = []
        for m in as_list(native(cfg, "mixes/mood/buckets/presets")):
            if isinstance(m, dict) and number(m.get("trackCount")) > 0 and re.match(r"^[a-z_-]{1,40}$", str(m.get("id") or "")):
                found.append({"type": "mood", "id": m["id"], "title": text(m.get("name")) or m["id"],
                              "count": number(m.get("trackCount"))})
        return found

    def discover():
        d = native(cfg, "discover/current")
        n = len(as_list(d.get("tracks"))) if isinstance(d, dict) else 0
        return [{"type": "discover", "id": "weekly", "title": "Discover Weekly", "count": n}] if n else []

    def genres():
        g = as_list((call(cfg, "getGenres").get("genres") or {}).get("genre"))
        g = [x for x in g if isinstance(x, dict) and x.get("value") and number(x.get("songCount")) > 0]
        g.sort(key=lambda x: -number(x.get("songCount")))
        return [{"type": "genre", "id": text(x["value"], 120), "title": text(x["value"], 120),
                 "count": number(x.get("songCount")), "albums": number(x.get("albumCount"))} for x in g[:60]]

    shelves = [
        section("discover", soft(discover)),
        section("moods", soft(moods)),
        section("random", soft(lambda: album_list(cfg, "random", 12))),
        section("genres", soft(genres)),
    ]
    return {"sections": [s for s in shelves if s]}


def cmd_star(args, cfg):
    kind = args.get("kind") or "song"
    field = {"song": "id", "album": "albumId", "artist": "artistId"}.get(kind)
    if not field:
        raise Fail("bad kind")
    call(cfg, "star" if args.get("on") else "unstar", **{field: safe_id(args.get("id"))})
    return {"starred": bool(args.get("on"))}


def cmd_lyrics(args, cfg):
    sid = safe_id(args.get("id"))
    try:
        r = call(cfg, "getLyricsBySongId", id=sid).get("lyricsList") or {}
    except Fail:
        r = {}
    for lyr in as_list(r.get("structuredLyrics")):
        if not isinstance(lyr, dict):
            continue
        lines = []
        for ln in as_list(lyr.get("line"))[:2000]:
            if isinstance(ln, dict):
                lines.append({"t": number(ln.get("start"), 0, 24 * 3600 * 1000) / 1000.0 if "start" in ln else -1,
                              "text": text(ln.get("value"), 400)})
        if lines:
            return {"synced": bool(lyr.get("synced")), "lines": lines}
    return {"synced": False, "lines": []}


def cmd_cover(args, cfg):
    cid = safe_id(args.get("id"))
    size = 512 if number(args.get("size")) > 160 else 160
    folder = os.path.join(cache_dir(), "covers")
    private_dir(cache_dir())
    private_dir(folder)
    name = "%s-%d.img" % (re.sub(r"[^A-Za-z0-9_-]", "_", cid), size)
    path = os.path.join(folder, name)
    if os.path.exists(path):
        os.utime(path, None)
        return {"path": path}
    data, ctype = fetch(api_url(cfg, "getCoverArt", {"id": cid, "size": size}), MAX_COVER)
    if not ctype.startswith("image/"):
        raise Fail("no cover")
    write_private(path, data, binary=True)
    if random.random() < 0.05:
        prune(folder, 800)
    return {"path": path}


def prune(folder, limit):
    try:
        files = [os.path.join(folder, n) for n in os.listdir(folder) if n.endswith(".img")]
        files.sort(key=os.path.getmtime, reverse=True)
        for p in files[limit:]:
            os.unlink(p)
    except OSError:
        pass


def cmd_scrobble(args, cfg):
    call(cfg, "scrobble", id=safe_id(args.get("id")), submission="true" if args.get("played") else "false")
    return {}


def cmd_playqueue(_args, cfg):
    """What the server holds as this user's playback: the queue the web player
    (or any other app) saved last."""
    r = call(cfg, "getPlayQueue").get("playQueue") or {}
    queue = songs(r.get("entry"))
    current = str(r.get("current") or "")
    index = next((i for i, s in enumerate(queue) if s["id"] == current), -1)
    return {
        "queue": queue,
        "index": index,
        "position": number(r.get("position"), 0, 24 * 3600 * 1000) / 1000.0,
        "changed": text(r.get("changed"), 40),
        "changedBy": text(r.get("changedBy"), 64),
    }


def cmd_savequeue(args, cfg):
    queue = [maybe_id(i) for i in as_list(args.get("ids"))]
    queue = [i for i in queue if i]
    index = number(args.get("index"), 0, len(queue))
    # A window around the song playing keeps the request well under URL limits.
    start = max(0, index - 50)
    window = queue[start:start + 200]
    if not window:
        call(cfg, "savePlayQueue")
        return {}
    current = queue[index] if index < len(queue) else window[0]
    position = int(max(0.0, float(args.get("position") or 0)) * 1000)
    call(cfg, "savePlayQueue", id=window, current=current, position=position)
    return {}


def queue_arg(args, key="songs"):
    queue = []
    for s in as_list(args.get(key))[:MAX_QUEUE]:
        if isinstance(s, dict):
            fixed = song(dict(s, coverArt=s.get("cover")))
            if fixed:
                queue.append(fixed)
    return queue


def cmd_play(args, cfg):
    queue = queue_arg(args)
    index = number(args.get("index"), 0, max(0, len(queue) - 1))
    if args.get("shuffle"):
        random.shuffle(queue)
        index = 0
    start_queue(cfg, queue, index)
    return {"queue": queue, "index": index}


def cmd_enqueue(args, cfg):
    with PLAYER_LOCK:
        return _enqueue(args, cfg)


def _enqueue(args, cfg):
    """Add songs after the one playing ("next") or at the end ("end")."""
    adding = queue_arg(args)
    queue = queue_arg(args, "queue")
    if not adding:
        raise Fail("nothing to add")
    if not queue or not mpv_alive():
        start_queue(cfg, adding, 0)
        return {"queue": adding, "index": 0, "started": True}
    index = number(args.get("index"), 0, len(queue))
    at = index + 1 if args.get("mode") == "next" else len(queue)
    for i, s in enumerate(adding):
        mpv_command(["loadfile", api_url(cfg, "stream", {"id": s["id"]}), "insert-at", at + i])
    queue = queue[:at] + adding + queue[at:]
    persist_queue(queue[:MAX_QUEUE])
    return {"queue": queue[:MAX_QUEUE], "index": index, "started": False}


def cmd_persist(args, _cfg):
    persist_queue(queue_arg(args, "queue"))
    return {}


def cmd_localqueue(_args):
    try:
        with open(os.path.join(runtime_dir(), "queue.json"), encoding="utf-8") as f:
            data = json.load(f)
        return {"queue": queue_arg(data, "queue")}
    except (OSError, ValueError, AttributeError):
        return {"queue": []}


# Commands that need no server config.
OFFLINE = {"status": cmd_status, "configure": cmd_configure, "localqueue": cmd_localqueue}

COMMANDS = {
    "ping": cmd_ping,
    "search": cmd_search,
    "library": cmd_library,
    "album": cmd_album,
    "artist": cmd_artist,
    "artistsongs": cmd_artistsongs,
    "playlist": cmd_playlist,
    "mix": cmd_mix,
    "mood": cmd_mood,
    "genre": cmd_genre,
    "discover": cmd_discover,
    "radio": cmd_radio,
    "shuffle": cmd_shuffle,
    "home": cmd_home,
    "explore": cmd_explore,
    "star": cmd_star,
    "lyrics": cmd_lyrics,
    "cover": cmd_cover,
    "scrobble": cmd_scrobble,
    "playqueue": cmd_playqueue,
    "savequeue": cmd_savequeue,
    "play": cmd_play,
    "enqueue": cmd_enqueue,
    "persist": cmd_persist,
}


def run(cmd, args):
    if not isinstance(args, dict):
        args = {}
    if cmd in OFFLINE:
        return OFFLINE[cmd](args)
    if cmd not in COMMANDS:
        raise Fail("unknown command")
    return COMMANDS[cmd](args, load_config())


# --- worker --------------------------------------------------------------------


class Worker:
    def __init__(self):
        self.lock = threading.Lock()
        self.busy = 0
        self.last = time.monotonic()
        self.pool = ThreadPoolExecutor(max_workers=6)

    def reply(self, obj):
        line = json.dumps(obj, separators=(",", ":")) + "\n"
        with self.lock:
            sys.stdout.write(line)
            sys.stdout.flush()

    def handle(self, rid, cmd, args):
        try:
            self.reply({"id": rid, "ok": True, "result": run(cmd, args)})
        except Fail as e:
            self.reply({"id": rid, "ok": False, "error": str(e)})
        except Exception as e:  # never let one request take the worker down
            self.reply({"id": rid, "ok": False, "error": "helper error: %s" % type(e).__name__})
        finally:
            with self.lock:
                self.busy -= 1
                self.last = time.monotonic()

    def watchdog(self):
        while True:
            time.sleep(5)
            with self.lock:
                idle = self.busy == 0 and time.monotonic() - self.last > IDLE_EXIT
            if idle:
                os._exit(0)

    def serve(self):
        threading.Thread(target=self.watchdog, daemon=True).start()
        for raw in sys.stdin:
            if len(raw) > 512 * 1024:
                continue
            try:
                req = json.loads(raw)
                rid = req.get("id")
                cmd = str(req.get("cmd") or "")
                args = req.get("args") or {}
            except (ValueError, AttributeError):
                continue
            with self.lock:
                self.busy += 1
                self.last = time.monotonic()
            self.pool.submit(self.handle, rid, cmd, args)
        self.pool.shutdown(wait=True)


def main(argv):
    if argv and argv[0] == "serve":
        Worker().serve()
        return 0
    if not argv:
        sys.stdout.write(__doc__)
        return 2
    try:
        args = json.loads(argv[1]) if len(argv) > 1 else {}
        result = run(argv[0], args)
    except ValueError:
        print(json.dumps({"ok": False, "error": "args must be JSON"}))
        return 2
    except Fail as e:
        print(json.dumps({"ok": False, "error": str(e)}))
        return 1
    print(json.dumps({"ok": True, "result": result}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
