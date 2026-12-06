import QtQuick
import qs.Commons
import qs.Commons as Commons
import qs.Ui

// First run: connect to a Kima server. The key is checked against the server
// before it is saved (to ~/.config/omarchy-kima/config.json, mode 600).
Item {
  id: root

  property var kima: null
  property var tr: null
  property color foreground: Commons.Color.foreground

  readonly property bool inputFocused: urlField.activeFocus || userField.activeFocus || keyField.activeFocus
  readonly property alias firstField: urlField
  property bool busy: false
  property string error: ""

  signal leftField()

  function t(key) { return tr ? tr.t(key) : key }

  function connect() {
    if (busy) return
    error = ""
    busy = true
    kima.configure(urlField.text.trim(), userField.text.trim(), keyField.text.trim(), function(ok, err) {
      root.busy = false
      if (!ok) root.error = root.errorText(err)
      else keyField.text = ""
    })
  }

  function errorText(code) {
    var key = "error." + String(code || "").replace(/ /g, "_")
    var s = t(key)
    return s === key ? t("error.generic").arg(String(code || "")) : s
  }

  onVisibleChanged: if (visible && kima && kima.serverUrl && urlField.text === "") urlField.text = kima.serverUrl

  function fieldKeys(event, next) {
    if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
      if (next) next.forceActiveFocus()
      else root.connect()
      event.accepted = true
    } else if (event.key === Qt.Key_Escape) {
      root.leftField()
    }
  }

  Column {
    anchors.centerIn: parent
    width: Math.min(parent.width, Style.space(360))
    spacing: Style.space(10)

    Text {
      anchors.horizontalCenter: parent.horizontalCenter
      textFormat: Text.PlainText
      text: "\u{F0387}"
      color: Commons.Color.accent
      font.family: Style.font.family
      font.pixelSize: Style.font.displayLarge * 1.4
    }
    Text {
      width: parent.width
      horizontalAlignment: Text.AlignHCenter
      textFormat: Text.PlainText
      text: root.t("setup.title")
      color: root.foreground
      font.family: Style.font.family
      font.pixelSize: Style.font.heading
      font.bold: true
    }
    Text {
      width: parent.width
      horizontalAlignment: Text.AlignHCenter
      wrapMode: Text.WordWrap
      textFormat: Text.PlainText
      text: root.t("setup.hint")
      color: Qt.rgba(root.foreground.r, root.foreground.g, root.foreground.b, 0.62)
      font.family: Style.font.family
      font.pixelSize: Style.font.bodySmall
    }

    TextField {
      id: urlField
      width: parent.width
      foreground: root.foreground
      placeholderText: root.t("setup.url")
      inputMethodHints: Qt.ImhUrlCharactersOnly | Qt.ImhNoAutoUppercase
      Keys.onPressed: function(event) { root.fieldKeys(event, userField) }
    }
    TextField {
      id: userField
      width: parent.width
      foreground: root.foreground
      placeholderText: root.t("setup.username")
      inputMethodHints: Qt.ImhNoAutoUppercase
      Keys.onPressed: function(event) { root.fieldKeys(event, keyField) }
    }
    TextField {
      id: keyField
      width: parent.width
      foreground: root.foreground
      password: true
      placeholderText: root.t("setup.key")
      Keys.onPressed: function(event) { root.fieldKeys(event, null) }
    }

    Button {
      anchors.horizontalCenter: parent.horizontalCenter
      text: root.busy ? root.t("setup.checking") : root.t("setup.connect")
      iconText: "\u{F0339}"
      bordered: true
      foreground: root.foreground
      onClicked: root.connect()
    }

    Text {
      width: parent.width
      horizontalAlignment: Text.AlignHCenter
      wrapMode: Text.WordWrap
      visible: root.error !== ""
      textFormat: Text.PlainText
      text: root.error
      color: Commons.Color.urgent
      font.family: Style.font.family
      font.pixelSize: Style.font.bodySmall
    }
  }
}
