# Kima for Omarchy

Your [Kima](https://github.com/Chevron7Locked/kima-hub) music server in the Omarchy bar. A note in the bar (with the song beside it while one plays) opens a keyboard-driven panel with everything you'd reach for in Kima web:

- **Now**: the song playing, wherever it plays, with seek, volume, like, shuffle and repeat, then the queue or synced lyrics.
- **Search**: artists, albums and songs as you type.
- **Library**: playlists, liked songs, albums, artists, and recently played, with a filter.
- **Home**: mixes made for you, recently played, recently added and most played.
- **Explore**: Discover Weekly, mood mixes, albums to explore and genres.
- **Pages** for albums, artists (top songs and albums), playlists, mixes, genres and moods, with Play, Shuffle and Like.

![The Kima panel](preview.png)

## In sync with Kima web

Kima keeps one playback state per account, and the widget follows it:

- **Kima web playing in a browser on this computer.** The widget shows that song live (position, cover, queue, lyrics) and its buttons, media keys and scroll wheel control the browser. The web player publishes its song through the browser's media controls (MPRIS), and the plugin recognises it as Kima by finding that song in the queue the web player saves on your server.
- **Playing here.** Songs play in mpv, and the queue is saved to your Kima server, so Kima web on any device shows the same song.
- **One player at a time.** Start something in the browser and the plugin's player pauses. Start something in the panel and the browser pauses.
- **Play here** (or `c`) moves what Kima web is playing, on this computer or another device, to this computer, from the same song and second.

## Before you start: a Kima server

This plugin is a client. It plays music from a [Kima](https://github.com/Chevron7Locked/kima-hub) server that you host yourself, on this computer, a home server or a VPS. It doesn't work without one.

**1. Run Kima** (1.13 or newer). With Docker, on any Linux machine that holds your music:

```bash
docker run -d \
  --name kima \
  -p 3030:3030 \
  -v /path/to/your/music:/music \
  -v kima_data:/data \
  --restart unless-stopped \
  chevron7locked/kima:latest
```

Open `http://<that machine>:3030` and create the first account, which becomes the admin. Kima then scans and analyses your library in the background. Kima's [README](https://github.com/Chevron7Locked/kima-hub) covers Docker Compose, updates, backups and GPU analysis.

**2. Make it reachable from this computer.** The plugin needs the address you'd type into a browser here:

| Kima runs | Address to use |
| --- | --- |
| On this computer | `http://localhost:3030` |
| On another machine at home | `http://192.168.1.20:3030` (its LAN address) |
| Away from home, over [Tailscale](https://tailscale.com) | `http://<machine name>:3030` or its `100.x` address |
| Behind your own domain and reverse proxy | `https://music.example.com` |

If you can open Kima web at that address in a browser on this computer, the plugin can reach it too. Outside your own network, use HTTPS or Tailscale, because the API key goes with every request.

**3. Make an API key.** In Kima web, open **Settings → API keys**, create one (name it `omarchy`, for example) and copy it. You'll paste it in the next step.

## Install

```bash
omarchy plugin add https://github.com/lexcode/omarchy-kima.git --enable
```

The Kima note appears in the bar. Click it and connect with the server's address, your Kima username and the API key. The key is checked against the server and saved to `~/.config/omarchy-kima/config.json` (mode 600). It never goes into the plugin folder and never appears on a command line.

To open the panel with Omarchy's music key, add to `~/.config/hypr/bindings.lua`:

```lua
o.rebind("SUPER + SHIFT + M", "Kima", { panel = "lexcode.kima" })
```

Update with `omarchy plugin update lexcode.kima`.

### Dependencies

On the computer: everything ships with Omarchy: `python3` (standard library only, no packages), `mpv`, and the shell.

On the server: Kima 1.13 or newer, with its OpenSubsonic API (on by default).

## Use

Click the bar widget for the panel, middle-click to play or pause, scroll to skip.

| Key | Does |
| --- | --- |
| `1`–`5` | Now, Search, Library, Home, Explore |
| `/` | Search |
| `j` `k` / `↑` `↓`, `g` `G` | Move, first, last |
| `Enter` | Play the song (with the rest of its album or list), or open |
| `Space` | Play / pause |
| `h` `l` / `←` `→` | Seek 10 s on Now; switch list in Library |
| `n` / `a` | Play next / add to queue |
| `L` | Like |
| `R` | Radio from the song |
| `A` / `o` | Go to artist / album |
| `m` or right click | The row's menu |
| `s` / `r` | Shuffle / repeat |
| `x`, `J` `K` | Remove from the queue, move it down / up |
| `y` | Queue or lyrics |
| `c` | Play here |
| `Esc` | Close the menu, go back, close |

From scripts: `omarchy-shell kima status | playPause | next | previous | stop | shuffle | continueHere`.

## How it works

| File | What |
| --- | --- |
| `Service.qml` | All state: the local player, the browser player found over MPRIS, the server's saved queue, and which one is in use. |
| `BarWidget.qml` | The bar icon and label. It loads the panel on first open and drops it a minute after it closes. |
| `Panel.qml`, `components/` | The panel: tabs, pages, row menu, keys. |
| `KimaModel.js` | Pure helpers (matching, rows, formatting), tested with node. |
| `backend/kima.py` | The only code that talks to the server. A worker that starts on demand and exits after 3 idle minutes. Standard library only, with bounded responses, checked ids and plain text. |

Network use: only your Kima server, only when you use the panel or something plays. While the panel is open and Kima plays elsewhere, it looks at the server's queue every 30 seconds. Nothing polls while the panel is closed. Covers are cached in `~/.cache/omarchy-kima`.

## Troubleshooting

| You see | Try |
| --- | --- |
| **Can't reach the Kima server.** | Open the same address in a browser on this computer. Check `http://` vs `https://` and the port (`:3030` unless a reverse proxy serves Kima). From outside your home network, connect Tailscale or use your public domain. A self-signed HTTPS certificate is refused: use plain `http://` on your LAN, or a real certificate (Let's Encrypt, Tailscale HTTPS). |
| **That address doesn't answer like a Kima server.** | The address reaches something else: the wrong port, a router page or a login page. Use the address of Kima web itself, without a path such as `/login`. |
| **server redirected elsewhere (login proxy?)** | A login proxy (Authelia, Authentik, Cloudflare Access…) sits in front of Kima. The plugin never follows a redirect to another host, so your key can't leak there. Let `/rest/` and `/api/` through the proxy without its login. |
| **Kima refused the API key.** | The key was revoked or mistyped, or the server is older than Kima 1.13 and doesn't accept API keys. Update Kima, make a new key and connect again. |
| **mpv didn't start.** / no sound | Run `mpv --version`. Check the output device with Omarchy's audio panel (`SUPER + CTRL + A`). |
| The widget doesn't follow Kima web | It follows Kima web only when it plays in a browser on this computer, logged in as the same user. From another device, open the panel and press **Play here** (`c`). |
| **Kima hasn't analysed enough songs for this mood yet.** | Mood mixes need Kima's audio analysis. Wait for it to finish on a new or large library. |
| Something else | Run any helper command from a terminal to see the full error, for example `python3 ~/.config/omarchy/plugins/lexcode.kima/backend/kima.py search '{"q": "love"}'`. |

## Develop

```bash
scripts/test.sh                                         # python + node tests
omarchy plugin validate .
python3 backend/kima.py search '{"q": "love"}'          # any helper command, from a terminal
```

## Remove

```bash
omarchy plugin remove lexcode.kima
rm -rf ~/.config/omarchy-kima ~/.cache/omarchy-kima     # settings (your API key) and covers
```

Revoke the API key in Kima web too, under Settings → API keys.

## License

MIT
