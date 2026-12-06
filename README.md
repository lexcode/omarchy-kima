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

## Install

```bash
omarchy plugin add https://github.com/lexcode/omarchy-kima.git --enable
```

Then open the widget and connect: your server's address, your Kima username, and an API key from Kima web (**Settings → API keys**). The key is checked against the server and saved to `~/.config/omarchy-kima/config.json` (mode 600). It never goes into the plugin folder, and never appears on a command line.

To open the panel with Omarchy's music key, add to `~/.config/hypr/bindings.lua`:

```lua
o.rebind("SUPER + SHIFT + M", "Kima", "omarchy-shell shell toggle lexcode.kima")
```

### Dependencies

Everything ships with Omarchy: `python3` (standard library only, no packages), `mpv`, and the shell. Kima 1.13 or newer, with its OpenSubsonic API (it is on by default).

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
