import QtQuick
import Quickshell
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "components"
import "KimaModel.js" as Model

// The Kima panel. BarWidget.qml loads it on first open and injects the bar,
// the anchor, the widget (the bar's identity for this popout) and the
// service.
//
// Tabs: Now (the song, wherever it plays, then the queue or lyrics), Search,
// Library (playlists, liked songs, albums, artists, recently played), Home
// (mixes made for you, recently played, added and most played) and Explore
// (Discover Weekly, moods, albums to explore, genres). Albums, artists,
// playlists, mixes, genres and moods open as pages on a stack over the tabs.
//
// Keys: 1-5 tabs · / search · j / k / ↑ / ↓ move · g / G first / last ·
// Enter play or open · Space play/pause · h / l seek 10 s on Now, switch
// list in Library · n play next · a add to queue · L like · R radio from the
// song · A go to artist · o go to album · m / . the row's menu · s shuffle ·
// r repeat · x remove from the queue · J / K move it down / up · y queue or
// lyrics · c continue here · Esc close the menu, leave the page, close.
Panel {
  id: root
  moduleName: Model.PLUGIN_ID
  ipcTarget: Model.PLUGIN_ID
  manageIpc: false

  property var anchorItem: null
  property var kima: null
  property var hostWidget: null
  readonly property var barIdentity: hostWidget || root
  readonly property color fg: bar ? bar.foreground : Commons.Color.foreground

  Commons.Translations { id: strings; directory: Qt.resolvedUrl("i18n") }

  readonly property var tabs: [
    { key: "now", icon: "\u{F0387}" },
    { key: "search", icon: "\u{F0349}" },
    { key: "library", icon: "\u{F0333}" },
    { key: "home", icon: "\u{F02DC}" },
    { key: "explore", icon: "\u{F018B}" }
  ]

  property string tab: "now"
  property var stack: []
  readonly property var page: stack.length > 0 ? stack[stack.length - 1] : null
  readonly property bool needsSetup: !!kima && kima.statusKnown && !kima.configured
  property bool returnPressed: false

  function setTab(key) {
    itemMenu.close()
    tab = key
    stack = []
    if (key === "search") Qt.callLater(focusSearch)
    else Qt.callLater(function() { keyCatcher.forceActiveFocus() })
  }

  function focusSearch() {
    searchView.field.forceActiveFocus()
    searchView.field.selectAll()
  }

  function push(item) {
    if (!item || !item.type) return
    itemMenu.close()
    stack = stack.concat([item])
    keyCatcher.forceActiveFocus()
  }

  function back() {
    if (stack.length === 0) return false
    itemMenu.close()
    stack = stack.slice(0, -1)
    keyCatcher.forceActiveFocus()
    return true
  }

  function handleEscape() {
    if (itemMenu.open) itemMenu.close()
    else if (!back()) close()
  }

  // The view the keyboard drives: the menu, else the page, else the tab.
  function activeView() {
    if (itemMenu.open) return itemMenu
    if (needsSetup) return null
    if (page) return pageView
    return { now: nowView, search: searchView, library: libraryView, home: homeView, explore: exploreView }[tab] || null
  }

  function activeList() {
    var v = activeView()
    return v ? v.results : null
  }

  function cursorRowItem() {
    var list = activeList()
    var row = list ? list.rowAt(list.cursorIndex) : null
    return row && row.kind === "item" ? row.item : null
  }

  // What n, a, L, A, o, R and m act on: the row under the cursor, else the
  // song playing.
  function targetItem() {
    var it = itemMenu.open ? null : cursorRowItem()
    if (it && it.type !== "action") return it
    return kima && kima.current && kima.current.id ? kima.current : null
  }

  // Enter or a click on a row. A song plays with the songs around it (the
  // album or playlist from there on); anything else opens as a page.
  function activateRow(view, row, index) {
    if (!row || !row.item || !kima) return
    var it = row.item
    if (it.type === "song") {
      var around = Model.songsAround(view.results.rows, index)
      kima.playSongs(around.songs.length > 0 ? around.songs : [it], Math.max(0, around.index))
      return
    }
    if (it.type === "action") {
      if (it.id === "shuffleLibrary") kima.shuffleLibrary()
      else if (it.id === "liked") push({ type: "liked", id: "liked", title: strings.t("library.liked") })
      return
    }
    push(it)
  }

  function openMenu(request) {
    if (!request || !request.item || !kima) return
    if (request.item.type === "action") return
    itemMenu.show(request)
  }

  function runMenuAction(action, req) {
    var it = req.item
    if (action === "play") kima.playItem(it)
    else if (action === "shuffle") kima.playItem(it, { shuffle: true })
    else if (action === "playNext") kima.enqueue(it, "next")
    else if (action === "addToQueue") kima.enqueue(it, "end")
    else if (action === "radio") kima.startRadio(it)
    else if (action === "like" || action === "unlike") kima.toggleStar(it)
    else if (action === "goAlbum") push({ type: "album", id: it.albumId, title: it.album, cover: it.cover })
    else if (action === "goArtist") push({ type: "artist", id: it.artistId, title: it.artist })
    else if (action === "open") push(it)
    else if (action === "remove") kima.removeFromQueue(req.queueIndex)
    keyCatcher.forceActiveFocus()
  }

  function moveCursor(dy) {
    var list = activeList()
    if (list) list.moveCursor(dy)
  }

  function activateCursor() {
    var v = activeView()
    var list = activeList()
    if (!v || !list) return
    if (list.cursorIndex < 0) { list.moveCursor(1); return }
    list.activateCursor()
  }

  function horizontal(dx) {
    if (itemMenu.open) return
    if (!page && tab === "now") { if (kima) kima.seekRelative(dx * 10) }
    else if (!page && tab === "library") libraryView.horizontal(dx)
  }

  function nowQueueCursor() {
    return !page && tab === "now" && !itemMenu.open && nowView.pane === "queue" ? nowView.results.cursorIndex : -1
  }

  function runKey(action) {
    if (!kima || action === "") return
    if (action.indexOf("tab:") === 0) { setTab(action.slice(4)); return }
    if (action === "search") { setTab("search"); return }
    var list = activeList()
    if (action === "top") { if (list) list.toTop(); return }
    if (action === "bottom") { if (list) list.toBottom(); return }
    if (action === "left" || action === "right") { horizontal(action === "right" ? 1 : -1); return }
    if (action === "pane") { if (tab === "now" && !page) nowView.cyclePane(); return }
    if (action === "continueHere") { kima.continueHere(); return }
    if (action === "repeat") { kima.cycleRepeat(); return }
    if (action === "shuffle") {
      if (page) pageView.playAll(true)
      else kima.shuffleQueue()
      return
    }
    if (action === "moveDown" || action === "moveUp") {
      var qi = nowQueueCursor()
      if (qi < 0) return
      var to = qi + (action === "moveDown" ? 1 : -1)
      kima.moveInQueue(qi, to)
      nowView.results.cursorIndex = Model.clamp(to, 0, kima.queue.length - 1)
      return
    }
    if (action === "remove") {
      var ri = nowQueueCursor()
      if (ri >= 0) kima.removeFromQueue(ri)
      return
    }
    var it = targetItem()
    if (!it) return
    if (action === "playNext") kima.enqueue(it, "next")
    else if (action === "addToQueue") kima.enqueue(it, "end")
    else if (action === "like") kima.toggleStar(it)
    else if (action === "radio") kima.startRadio(it)
    else if (action === "artist" && it.artistId) push({ type: "artist", id: it.artistId, title: it.artist })
    else if (action === "artist" && it.type === "artist") push(it)
    else if (action === "album" && it.albumId) push({ type: "album", id: it.albumId, title: it.album, cover: it.cover })
    else if (action === "menu") {
      var qc = nowQueueCursor()
      openMenu({ item: it, queueIndex: qc >= 0 && cursorRowItem() === it ? qc : -1 })
    }
  }

  function errorText(code) {
    if (String(code).indexOf("notice.") === 0) return strings.t(code)
    var key = "error." + String(code || "").replace(/ /g, "_")
    var s = strings.t(key)
    return s === key ? strings.t("error.generic").arg(String(code || "")) : s
  }

  onOpenedChanged: {
    if (!opened) { itemMenu.close(); return }
    if (tab === "search" && !page) Qt.callLater(focusSearch)
  }

  KeyboardPanel {
    id: panel
    anchorItem: root.anchorItem
    owner: root.barIdentity
    bar: root.bar
    open: root.opened
    focusTarget: root.needsSetup ? setupView.firstField
      : root.tab === "search" && !root.page && !itemMenu.open ? searchView.field : keyCatcher
    contentWidth: panel.fittedContentWidth(Style.space(460))
    contentHeight: panel.fittedContentHeight(Style.space(620))

    PanelKeyCatcher {
      id: keyCatcher
      anchors.fill: parent
      blocked: searchView.inputFocused || libraryView.inputFocused || setupView.inputFocused

      onCloseRequested: root.handleEscape()
      onTabRequested: function(direction) { root.switchPanel(direction) }
      onMoveRequested: function(dx, dy) {
        if (dy !== 0) root.moveCursor(dy)
        else if (dx !== 0) root.horizontal(dx)
      }
      onReturnRequested: {
        root.returnPressed = true
        root.activateCursor()
      }
      onActivateRequested: {
        // Enter also emits activate; only Space means play/pause.
        if (root.returnPressed) { root.returnPressed = false; return }
        if (root.kima) root.kima.togglePause()
      }
      onDeleteRequested: root.runKey("remove")
      onTextKey: function(text, modifiers) {
        if (modifiers & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier)) return
        root.runKey(Model.keyAction(text))
      }

      // ---- header: back, tabs ----
      Item {
        id: header
        width: parent.width
        height: tabRow.implicitHeight
        visible: !root.needsSetup
        readonly property bool compact: probe.labelsWidth > width

        Row {
          id: probe
          visible: false
          readonly property real labelsWidth: implicitWidth + Style.space(44)
          spacing: Style.space(4)
          Repeater {
            model: root.tabs
            Button {
              required property var modelData
              text: strings.t("tab." + modelData.key)
            }
          }
        }

        Row {
          id: tabRow
          spacing: Style.space(4)

          Button {
            visible: !!root.page
            iconText: Commons.I18n.rightToLeft ? "\u{F0054}" : "\u{F004D}"
            tooltipText: strings.t("action.back") + " (Esc)"
            foreground: root.fg
            onClicked: root.back()
          }

          Repeater {
            model: root.tabs
            Button {
              required property var modelData
              required property int index
              text: header.compact ? "" : strings.t("tab." + modelData.key)
              iconText: header.compact ? modelData.icon : ""
              tooltipText: strings.t("tab." + modelData.key) + " (" + (index + 1) + ")"
              selected: root.tab === modelData.key && !root.page
              foreground: root.fg
              onClicked: root.setTab(modelData.key)
            }
          }
        }
      }

      // ---- notices and errors ----
      Rectangle {
        id: banner
        anchors.top: header.bottom
        anchors.topMargin: visible ? Style.space(8) : 0
        width: parent.width
        height: visible ? bannerText.implicitHeight + Style.space(12) : 0
        visible: !root.needsSetup && !!root.kima && (root.kima.notice !== "" || root.kima.lastError === "auth failed")
        radius: Style.spacing.labelGap
        color: root.kima && root.kima.lastError === "auth failed" && root.kima.notice === ""
          ? Qt.rgba(Commons.Color.urgent.r, Commons.Color.urgent.g, Commons.Color.urgent.b, 0.15)
          : Qt.rgba(Commons.Color.accent.r, Commons.Color.accent.g, Commons.Color.accent.b, 0.14)

        Text {
          id: bannerText
          anchors.verticalCenter: parent.verticalCenter
          anchors.left: parent.left
          anchors.right: parent.right
          anchors.leftMargin: Style.space(10)
          anchors.rightMargin: Style.space(10)
          wrapMode: Text.WordWrap
          textFormat: Text.PlainText
          text: !root.kima ? "" : root.kima.notice !== "" ? root.errorText(root.kima.notice) : root.errorText(root.kima.lastError)
          color: root.fg
          font.family: Style.font.family
          font.pixelSize: Style.font.caption
        }
      }

      // ---- content ----
      Item {
        id: content
        anchors.top: banner.bottom
        anchors.topMargin: Style.space(12)
        anchors.bottom: parent.bottom
        width: parent.width

        SetupView {
          id: setupView
          anchors.fill: parent
          visible: root.needsSetup
          kima: root.kima
          tr: strings
          foreground: root.fg
          onLeftField: keyCatcher.forceActiveFocus()
        }

        Item {
          anchors.fill: parent
          visible: !root.needsSetup

          NowView {
            id: nowView
            anchors.fill: parent
            visible: root.tab === "now" && !root.page
            active: root.opened && visible
            kima: root.kima
            tr: strings
            bar: root.bar
            foreground: root.fg
            onMenuRequested: function(req) { root.openMenu(req) }
            onOpenRequested: function(item) { root.push(item) }
          }

          SearchView {
            id: searchView
            anchors.fill: parent
            visible: root.tab === "search" && !root.page
            kima: root.kima
            tr: strings
            foreground: root.fg
            onActivated: function(row, i) { root.activateRow(searchView, row, i) }
            onMenuRequested: function(row, i) { root.openMenu({ item: row.item }) }
            onLeftField: keyCatcher.forceActiveFocus()
          }

          LibraryView {
            id: libraryView
            anchors.fill: parent
            visible: root.tab === "library" && !root.page
            active: root.opened && visible
            kima: root.kima
            tr: strings
            foreground: root.fg
            onActivated: function(row, i) { root.activateRow(libraryView, row, i) }
            onMenuRequested: function(row, i) { root.openMenu({ item: row.item }) }
            onLeftField: keyCatcher.forceActiveFocus()
          }

          ShelfView {
            id: homeView
            anchors.fill: parent
            visible: root.tab === "home" && !root.page
            active: root.opened && visible
            command: "home"
            kima: root.kima
            tr: strings
            foreground: root.fg
            caps: ({ mixes: 6, recent: 5, newest: 5, frequent: 5 })
            leading: [{ type: "action", id: "shuffleLibrary", title: strings.t("action.shuffleLibrary"),
                        subtitle: strings.t("action.shuffleLibraryHint"), glyph: "\u{F049F}" }]
            onActivated: function(row, i) { root.activateRow(homeView, row, i) }
            onMenuRequested: function(row, i) { root.openMenu({ item: row.item }) }
          }

          ShelfView {
            id: exploreView
            anchors.fill: parent
            visible: root.tab === "explore" && !root.page
            active: root.opened && visible
            command: "explore"
            kima: root.kima
            tr: strings
            foreground: root.fg
            caps: ({ discover: 1, moods: 6, random: 5, genres: 12 })
            onActivated: function(row, i) { root.activateRow(exploreView, row, i) }
            onMenuRequested: function(row, i) { root.openMenu({ item: row.item }) }
          }

          PageView {
            id: pageView
            anchors.fill: parent
            visible: !!root.page
            page: root.page
            kima: root.kima
            tr: strings
            foreground: root.fg
            onActivated: function(row, i) { root.activateRow(pageView, row, i) }
            onMenuRequested: function(row, i) { root.openMenu({ item: row.item, page: row.page === true }) }
          }

          ItemMenu {
            id: itemMenu
            anchors.fill: parent
            kima: root.kima
            tr: strings
            foreground: root.fg
            onClosed: keyCatcher.forceActiveFocus()
            onChosen: function(action, req) { root.runMenuAction(action, req) }
          }
        }
      }
    }
  }
}
