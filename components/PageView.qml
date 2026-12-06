import QtQuick
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "../KimaModel.js" as Model

// A page pushed over the tabs: an album, artist, playlist, mix, genre, mood
// or Discover Weekly. A header with the cover and Play / Shuffle (and Like
// for albums and artists), then the songs; an artist's page has its top
// songs and albums, a genre's its albums and songs.
Item {
  id: root

  property var kima: null
  property var tr: null
  property color foreground: Commons.Color.foreground
  property var page: null           // the item opened: { type, id, title, ... }

  readonly property alias results: list

  property var head: page
  property var songs: []
  property var albums: []
  property var expanded: ({})
  property int seq: 0

  signal activated(var row, int index)
  signal menuRequested(var row, int index)

  function t(key) { return tr ? tr.t(key) : key }

  // A function, not a binding: onPageChanged can run before a binding on
  // `page` has caught up.
  function commandFor(p) {
    return p ? ({ album: "album", artist: "artist", playlist: "playlist", mix: "mix", genre: "genre", mood: "mood",
                  discover: "discover", liked: "library", radio: "radio" })[p.type] || "" : ""
  }

  function load() {
    var command = commandFor(page)
    if (!page || !kima || !command) return
    var mine = ++seq
    head = page
    songs = []
    albums = []
    expanded = ({})
    list.loading = true
    list.errorText = ""
    var args = page.type === "liked" ? { kind: "liked" } : { id: page.id }
    kima.request(command, args, function(ok, r, err) {
      if (ok && page.type === "liked") r = { songs: r.items || [] }
      if (mine !== root.seq) return
      list.loading = false
      if (!ok) { list.errorText = err; return }
      if (r.item) {
        // Keep what the list knew when the server leaves it out (a mix's cover).
        var merged = {}
        for (var k in root.page) merged[k] = root.page[k]
        for (var k2 in r.item) if (r.item[k2] !== "" && r.item[k2] !== undefined) merged[k2] = r.item[k2]
        root.head = merged
      }
      root.songs = r.songs || []
      root.albums = r.albums || []
      list.cursorIndex = -1
    })
  }

  onPageChanged: load()
  onKimaChanged: load()

  readonly property bool isArtist: !!page && page.type === "artist"
  readonly property bool isAlbum: !!page && page.type === "album"

  readonly property var rows: {
    if (isArtist) return Model.sectionRows([
      { key: "top", title: t("section.topSongs"), items: songs, cap: 5 },
      { key: "albums", title: t("section.albums"), items: albums }
    ], expanded, t("action.showAll"))
    if (page && page.type === "genre") return Model.sectionRows([
      { key: "albums", title: t("section.albums"), items: albums, cap: 4 },
      { key: "songs", title: t("section.songs"), items: songs }
    ], expanded, t("action.showAll"))
    return Model.sectionRows([{ key: "songs", title: "", items: songs }], {}, "")
  }

  readonly property string headSubtitle: {
    var h = head
    if (!h) return ""
    var parts = []
    if (h.type === "album") {
      if (h.artist) parts.push(h.artist)
      if (h.year > 0) parts.push(String(h.year))
    } else if (h.subtitle) {
      parts.push(h.subtitle)
    } else {
      parts.push(t("kind." + h.type))
    }
    if (songs.length > 0 && !isArtist && tr) parts.push(tr.tn("count.songs", songs.length).arg(Commons.I18n.formatNumber(songs.length)))
    var total = 0
    for (var i = 0; i < songs.length; i++) total += songs[i].duration || 0
    if (total > 0 && !isArtist) parts.push(Model.formatTime(total))
    return parts.join(" · ")
  }

  // Play / Shuffle: an artist plays all its albums' songs through the
  // helper; everything else plays the songs on the page.
  function playAll(shuffle) {
    if (isArtist) { kima.playItem(page, { shuffle: shuffle }); return }
    if (songs.length > 0) kima.playSongs(songs, 0, { shuffle: shuffle })
  }

  // What M (the page's menu) acts on.
  function pageItem() { return head }

  Item {
    id: header
    width: parent.width
    height: Style.space(96)

    CoverArt {
      id: art
      width: Style.space(96)
      height: Style.space(96)
      kima: root.kima
      foreground: root.foreground
      coverId: root.head && root.head.cover ? String(root.head.cover) : ""
      fetchSize: 512
      round: root.isArtist
      glyph: ({ album: "\u{F0025}", artist: "\u{F0803}", playlist: "\u{F0CB8}", mix: "\u{F0E7C}", genre: "\u{F0A08}",
                mood: "\u{F0785}", discover: "\u{F0E2C}" })[root.page ? root.page.type : ""] || "\u{F0387}"
    }

    Column {
      anchors.left: art.right
      anchors.leftMargin: Style.space(14)
      anchors.right: parent.right
      anchors.verticalCenter: parent.verticalCenter
      spacing: Style.space(4)

      Text {
        width: parent.width
        textFormat: Text.PlainText
        text: root.head ? String(root.head.title || "") : ""
        color: root.foreground
        font.family: Style.font.family
        font.pixelSize: Style.font.heading
        font.bold: true
        elide: Text.ElideRight
        maximumLineCount: 2
        wrapMode: Text.Wrap
      }

      Text {
        width: parent.width
        textFormat: Text.PlainText
        text: root.headSubtitle
        color: Qt.rgba(root.foreground.r, root.foreground.g, root.foreground.b, 0.62)
        font.family: Style.font.family
        font.pixelSize: Style.font.caption
        elide: Text.ElideRight
        visible: text !== ""
      }

      Row {
        spacing: Style.space(4)
        topPadding: Style.space(4)

        Button {
          iconText: "\u{F040A}"
          text: root.t("action.play")
          foreground: root.foreground
          fontSize: Style.font.bodySmall
          bordered: true
          onClicked: root.playAll(false)
        }
        Button {
          iconText: "\u{F049F}"
          tooltipText: root.t("action.shuffle")
          foreground: root.foreground
          onClicked: root.playAll(true)
        }
        Button {
          visible: root.isAlbum || root.isArtist
          iconText: !!root.kima && (root.kima.starRevision, root.kima.isStarred(root.head)) ? "\u{F02D1}" : "\u{F02D5}"
          tooltipText: root.t("action.like")
          foreground: root.foreground
          onClicked: root.kima.toggleStar(root.head)
        }
        Button {
          iconText: "\u{F01D9}"
          tooltipText: root.t("action.more")
          foreground: root.foreground
          onClicked: root.menuRequested({ kind: "item", item: root.head, page: true }, -1)
        }
      }
    }
  }

  ResultList {
    id: list
    anchors.top: header.bottom
    anchors.topMargin: Style.space(12)
    anchors.bottom: parent.bottom
    width: parent.width
    kima: root.kima
    tr: root.tr
    foreground: root.foreground
    rows: root.rows
    numbered: root.isAlbum
    emptyText: root.t("state.empty")
    onActivated: function(row, i) {
      if (row.kind === "more") { root.expanded = Model.withKey(root.expanded, row.key); return }
      root.activated(row, i)
    }
    onMenuRequested: function(row, i) { root.menuRequested(row, i) }
  }
}
