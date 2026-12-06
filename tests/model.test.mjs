// Tests for KimaModel.js: node --test tests/
import { test } from "node:test"
import assert from "node:assert/strict"
import { readFileSync, readdirSync } from "node:fs"
import { dirname, join } from "node:path"
import { fileURLToPath } from "node:url"

const root = join(dirname(fileURLToPath(import.meta.url)), "..")
const source = readFileSync(join(root, "KimaModel.js"), "utf8").replace(/^\.pragma library/m, "")
const mod = { exports: {} }
new Function("module", source)(mod)
const M = mod.exports

test("fold evens out case, accents and punctuation", () => {
  assert.equal(M.fold("Beyoncé — Halo (Live)"), "beyonce halo live")
  assert.equal(M.fold("  Go   Easy "), "go easy")
  assert.equal(M.fold("宇多田ヒカル"), "宇多田ヒカル")
})

test("matchSong finds the web player's song in the server queue", () => {
  const queue = [
    { id: "a", title: "Flower In A Hurricane", artist: "Grand Theft Auto VI" },
    { id: "b", title: "Starting From Zero (feat. Michael McDonald)", artist: "Grand Theft Auto VI" },
  ]
  assert.equal(M.matchSong("Starting From Zero (feat. Michael McDonald)", "Grand Theft Auto VI", queue).id, "b")
  assert.equal(M.matchSong("starting from zero feat michael mcdonald", "grand theft auto vi", queue).id, "b")
  // The web shows the first artist; the server may list more.
  assert.equal(M.matchSong("Go", "A", [{ id: "c", title: "Go", artist: "A & B" }]).id, "c")
  // Same title, other artist: another player's song, not Kima's.
  assert.equal(M.matchSong("Flower In A Hurricane", "Someone Else", queue), null)
  assert.equal(M.matchSong("", "x", queue), null)
  assert.equal(M.matchSong("Untitled", "Unknown Artist", [{ id: "d", title: "Untitled", artist: "" }]).id, "d")
})

test("own mpv is never taken for the browser", () => {
  assert.ok(M.isMpvIdentity("mpv", ""))
  assert.ok(M.isMpvIdentity("mpv Media Player", ""))
  assert.ok(!M.isMpvIdentity("Chrome", "google-chrome"))
  assert.ok(!M.isMpvIdentity("Chromium", ""))
})

test("pickSource: which player the widget follows", () => {
  const base = { localPlaying: false, browserPlaying: false, lastActive: "", hasLocal: false, hasBrowser: false, hasRemote: false }
  const cases = [
    [{}, ""],
    [{ hasRemote: true }, "remote"],
    [{ localPlaying: true, hasLocal: true, browserPlaying: true, hasBrowser: true }, "local"],
    [{ browserPlaying: true, hasBrowser: true, hasLocal: true }, "browser"],
    [{ hasLocal: true, hasBrowser: true, lastActive: "browser" }, "browser"],
    [{ hasLocal: true, hasBrowser: true, lastActive: "local" }, "local"],
    [{ hasLocal: true, hasBrowser: true }, "local"],
    [{ hasBrowser: true, lastActive: "local" }, "browser"],
    [{ hasBrowser: true, hasRemote: true }, "browser"],
  ]
  for (const [s, want] of cases) assert.equal(M.pickSource({ ...base, ...s }), want, JSON.stringify(s))
})

test("formatTime", () => {
  assert.equal(M.formatTime(0), "0:00")
  assert.equal(M.formatTime(65.9), "1:05")
  assert.equal(M.formatTime(3725), "1:02:05")
  assert.equal(M.formatTime(-4), "0:00")
})

test("lyricIndex follows synced lines", () => {
  const lines = [{ t: 0, text: "a" }, { t: 5, text: "b" }, { t: 9, text: "c" }]
  assert.equal(M.lyricIndex(lines, 0), 0)
  assert.equal(M.lyricIndex(lines, 6), 1)
  assert.equal(M.lyricIndex(lines, 100), 2)
  assert.equal(M.lyricIndex([{ t: -1, text: "plain" }], 3), -1)
})

test("sectionRows caps, expands and skips empty sections", () => {
  const rows = M.sectionRows([
    { key: "a", title: "A", items: [1, 2, 3].map(i => ({ id: i })), cap: 2 },
    { key: "empty", title: "E", items: [] },
    { key: "b", title: "", items: [{ id: 9 }] },
  ], {}, "Show all")
  assert.deepEqual(rows.map(r => r.kind), ["header", "item", "item", "more", "item"])
  const open = M.sectionRows([{ key: "a", title: "A", items: [{}, {}, {}], cap: 2 }], { a: true }, "x")
  assert.equal(open.filter(r => r.kind === "item").length, 3)
})

test("songsAround plays the section from the chosen song", () => {
  const rows = M.sectionRows([
    { key: "artists", title: "Artists", items: [{ type: "artist", id: "ar" }] },
    { key: "songs", title: "Songs", items: [{ type: "song", id: "s1" }, { type: "song", id: "s2" }] },
  ], {}, "")
  const around = M.songsAround(rows, 4)
  assert.deepEqual(around.songs.map(s => s.id), ["s1", "s2"])
  assert.equal(around.index, 1)
  assert.equal(M.songsAround(rows, 1).index, -1)
})

test("stepCursor skips headers", () => {
  const rows = [{ kind: "header" }, { kind: "item" }, { kind: "header" }, { kind: "item" }]
  assert.equal(M.stepCursor(rows, 1, 1), 3)
  assert.equal(M.stepCursor(rows, 3, -1), 1)
  assert.equal(M.stepCursor(rows, 3, 1), 3)
  assert.equal(M.firstSelectable(rows), 1)
})

test("queue edits", () => {
  assert.deepEqual(M.removeAt([1, 2, 3], 1), [1, 3])
  assert.deepEqual(M.moveItem([1, 2, 3], 0, 2), [2, 3, 1])
  assert.deepEqual(M.queueIds([{ id: "a" }, null, { id: "b" }]), ["a", "b"])
})

test("plain neutralises markup for tooltip sinks", () => {
  const out = M.plain('<img src="https://example.invalid/t"> & <b>x</b>')
  assert.ok(!out.includes("<") && !out.includes(">") && !out.includes("&"))
})

test("every QML Text shows plain text", () => {
  const files = ["BarWidget.qml", "Panel.qml", "Service.qml",
    ...readdirSync(join(root, "components")).map(f => join("components", f))]
  for (const f of files) {
    const qml = readFileSync(join(root, f), "utf8")
    const re = /\bText\s*\{/g
    let m
    while ((m = re.exec(qml))) {
      // The block up to its closing brace at the same depth.
      let depth = 0, i = m.index + m[0].length - 1, end = i
      for (; i < qml.length; i++) {
        if (qml[i] === "{") depth++
        else if (qml[i] === "}" && --depth === 0) { end = i; break }
      }
      const block = qml.slice(m.index, end)
      assert.ok(/textFormat:\s*Text\.PlainText/.test(block), `${f}: Text without PlainText at ${qml.slice(0, m.index).split("\n").length}`)
    }
  }
})

test("translations: every key used exists in en.json", () => {
  const en = JSON.parse(readFileSync(join(root, "i18n", "en.json"), "utf8"))
  const files = ["BarWidget.qml", "Panel.qml", ...readdirSync(join(root, "components")).map(f => join("components", f))]
  for (const f of files) {
    const qml = readFileSync(join(root, f), "utf8")
    for (const m of qml.matchAll(/\.t\("([a-zA-Z.]+)"\)/g)) assert.ok(m[1] in en, `${f}: missing ${m[1]}`)
    for (const m of qml.matchAll(/\.tn\("([a-zA-Z.]+)"/g)) assert.ok(m[1] in en, `${f}: missing ${m[1]}`)
  }
})
