import QtQuick
import qs.Ui
import qs.Commons
import qs.Commons as Commons
import "KimaModel.js" as Model

// Kima in the bar: a note while idle, the song beside it while something
// plays, here or in the Kima web app. Left or right click opens the panel,
// middle click plays or pauses, the wheel skips. All state lives in
// Service.qml; the panel is built on first open and dropped a while after
// it closes.
BarWidget {
  id: root
  moduleName: Model.PLUGIN_ID

  property var kima: null
  readonly property var track: kima ? kima.current : null
  readonly property bool playing: !!kima && kima.playing
  readonly property bool hasMedia: !!kima && kima.hasMedia
  readonly property string title: track ? String(track.title || "") : ""
  readonly property string artist: track ? String(track.artist || "") : ""

  // The shell injects `bar` after the widget is built; these keep the first
  // bindings from reading through null.
  readonly property color barFg: bar ? bar.barForeground : Commons.Color.foreground
  readonly property string fontFamily: bar ? bar.fontFamily : Style.font.family

  readonly property bool showTitle: setting("showTitle", true) !== false
  readonly property real maxLabelWidth: Math.max(60, Number(setting("maxLabelWidth", 200)) || 200)
  readonly property bool acceptsUnderFullscreen: true

  readonly property string iconMusic: "\u{F0387}"
  readonly property string iconPause: "\u{F03E4}"
  readonly property string iconWeb: "\u{F059F}"

  Commons.Translations { id: strings; directory: Qt.resolvedUrl("i18n") }

  function resolveService() {
    var found = bar && bar.shell && typeof bar.shell.serviceFor === "function" ? bar.shell.serviceFor(Model.PLUGIN_ID) : null
    if (found !== kima) kima = found
  }

  Timer {
    interval: 250
    repeat: true
    running: root.kima === null && root.bar !== null
    onTriggered: root.resolveService()
  }

  // ---- the panel -----------------------------------------------------------------
  // Bar.findPanelWidget (the hotkey's panel = "lexcode.kima") wants open,
  // close and opened on the widget itself.

  readonly property bool opened: panelLoader.item ? panelLoader.item.opened === true : false
  readonly property bool popoutSwitchClosing: panelLoader.item ? panelLoader.item.popoutSwitchClosing === true : false
  property bool panelWanted: false
  property bool openWhenLoaded: false
  property bool reportedOpen: false

  function open() {
    panelWanted = true
    if (panelLoader.item) panelLoader.item.open()
    else openWhenLoaded = true
  }

  function close() {
    openWhenLoaded = false
    if (panelLoader.item) panelLoader.item.close()
  }

  function toggle() { opened ? close() : open() }

  function closeForPopoutSwitch() {
    if (panelLoader.item) panelLoader.item.closeForPopoutSwitch()
  }

  function injectPanel() {
    var target = panelLoader.item
    if (!target) return
    target.bar = root.bar
    target.settings = root.settings
    target.anchorItem = root
    target.hostWidget = root
    target.kima = root.kima
  }

  function syncOpenReport() {
    if (!kima || opened === reportedOpen) return
    reportedOpen = opened
    kima.panelOpenChanged(opened)
  }

  onBarChanged: { resolveService(); injectPanel() }
  onSettingsChanged: injectPanel()
  onKimaChanged: { injectPanel(); syncOpenReport() }
  onOpenedChanged: {
    if (opened) unloadTimer.stop()
    else unloadTimer.restart()
    syncOpenReport()
  }
  Component.onDestruction: if (reportedOpen && kima) kima.panelOpenChanged(false)

  Timer {
    id: unloadTimer
    interval: 60000
    onTriggered: {
      if (root.opened) return
      root.panelWanted = false
      Qt.callLater(gc)
    }
  }

  Loader {
    id: panelLoader
    active: root.panelWanted
    source: Qt.resolvedUrl("Panel.qml")
    visible: false
    onLoaded: {
      root.injectPanel()
      if (root.openWhenLoaded) {
        root.openWhenLoaded = false
        item.open()
      }
    }
  }

  // ---- in the bar ------------------------------------------------------------------

  implicitWidth: row.implicitWidth + Style.space(14)
  implicitHeight: barSize

  Row {
    id: row
    anchors.centerIn: parent
    spacing: Style.space(6)

    Text {
      id: glyph
      textFormat: Text.PlainText
      anchors.verticalCenter: parent.verticalCenter
      text: root.hasMedia && !root.playing ? root.iconPause : root.iconMusic
      property real dim: root.playing ? 1 : 1.5
      color: Qt.darker(root.barFg, dim)
      font.family: root.fontFamily
      font.pixelSize: Style.font.body
      Behavior on dim {
        enabled: !root.bar || root.bar.foregroundAnimationEnabled
        NumberAnimation { duration: Style.duration(160) }
      }
    }

    Item {
      id: scrollClip
      width: Math.min(root.maxLabelWidth, labelText.implicitWidth)
      height: glyph.height
      clip: true
      anchors.verticalCenter: parent.verticalCenter
      visible: root.showTitle && root.hasMedia && !root.vertical && root.title !== ""
        && !!root.kima && root.kima.source !== "remote"

      Text {
        id: labelText
        textFormat: Text.PlainText
        text: root.title + (root.artist ? "  ·  " + root.artist : "")
        color: root.barFg
        font.family: root.fontFamily
        font.pixelSize: Style.font.body
        anchors.verticalCenter: parent.verticalCenter

        property bool needsScroll: implicitWidth > scrollClip.width

        // Every frame of the scroll redraws the bar: only while playing and
        // actually on screen.
        NumberAnimation on x {
          running: labelText.needsScroll && scrollClip.visible && root.playing && root.visible
            && !!root.bar && !root.bar.barHidden && !root.underFullscreen && !root.bar.sessionLocked
            && !root.opened && !Style.reduceMotion
          onRunningChanged: if (!running) labelText.x = 0
          loops: Animation.Infinite
          duration: Style.duration(Math.max(6000, labelText.implicitWidth * 25))
          from: scrollClip.width
          to: -labelText.implicitWidth
          easing.type: Easing.Linear
        }
      }
    }
  }

  property real wheelRemainder: 0
  property real lastWheelAt: 0

  MouseArea {
    anchors.fill: parent
    hoverEnabled: true
    cursorShape: Qt.PointingHandCursor
    acceptedButtons: Qt.LeftButton | Qt.RightButton | Qt.MiddleButton

    onClicked: function(mouse) {
      if (mouse.button === Qt.MiddleButton && root.kima) root.kima.togglePause()
      else root.toggle()
    }
    onWheel: function(wheel) {
      if (!root.kima || !root.kima.canControl) return
      var now = Date.now()
      if (now - root.lastWheelAt < 250) return
      root.lastWheelAt = now
      if (wheel.angleDelta.y > 0) root.kima.previous()
      else if (wheel.angleDelta.y < 0) root.kima.next()
    }
    onEntered: if (root.bar && !root.opened) root.bar.showTooltip(root, root.tooltip())
    onExited: if (root.bar) root.bar.hideTooltip(root)
  }

  function tooltip() {
    if (!root.hasMedia) return strings.t("tooltip.idle")
    var line = Model.plain(root.title + (root.artist ? " — " + root.artist : ""))
    if (root.kima.source === "browser") return strings.t("tooltip.web").arg(line)
    if (root.kima.source === "remote") return strings.t("tooltip.remote").arg(line)
    return line
  }
}
