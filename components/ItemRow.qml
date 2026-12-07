import QtQuick
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "../KimaModel.js" as Model

// One row of any list: a song, album, artist, playlist, mix, genre, mood or
// an action. Title and subtitle come from the server: plain text only.
Item {
  id: root

  property var kima: null
  property var tr: null
  property var item: null
  property bool cursor: false
  property bool current: false      // the song playing
  property bool showCover: true
  property int number: -1            // track number instead of a cover
  property bool hideAlbum: false     // on the album's own page
  property color foreground: Commons.Color.foreground

  signal clicked()
  signal rightClicked()
  signal menuClicked()

  readonly property string type: item ? String(item.type || "") : ""
  readonly property color muted: Qt.rgba(foreground.r, foreground.g, foreground.b, 0.62)
  readonly property bool hovered: mouse.containsMouse

  function t(key) { return tr ? tr.t(key) : key }
  function n(value) { return Commons.I18n.formatNumber(value) }

  readonly property string glyph: item && item.glyph ? String(item.glyph) : ({
    song: "\u{F0387}", album: "\u{F0025}", artist: "\u{F0803}", playlist: "\u{F0CB8}", mix: "\u{F0333}",
    genre: "\u{F04FC}", mood: "\u{F0785}", discover: "\u{F018C}", liked: "\u{F02D1}", radio: "\u{F0439}",
    action: "\u{F049F}"
  })[type] || "\u{F0387}"

  readonly property string subtitle: {
    var it = item
    if (!it) return ""
    if (it.subtitle && type !== "song") return String(it.subtitle)
    if (type === "song") return (hideAlbum ? [it.artist] : [it.artist, it.album]).filter(function(x) { return !!x }).join(" · ")
    if (type === "album") return [it.artist, it.year > 0 ? String(it.year) : ""].filter(function(x) { return !!x }).join(" · ")
    if (type === "artist") return it.count > 0 ? (tr ? tr.tn("count.albums", it.count).arg(n(it.count)) : "") : t("kind.artist")
    if (type === "playlist" || type === "mix" || type === "mood" || type === "discover" || type === "genre" || type === "liked")
      return it.count > 0 && tr ? tr.tn("count.songs", it.count).arg(n(it.count)) : t("kind." + type)
    return ""
  }

  readonly property string detail: item && type === "song" && item.duration > 0 ? Model.formatTime(item.duration) : ""

  implicitHeight: Style.space(44)
  width: parent ? parent.width : 0

  Rectangle {
    anchors.fill: parent
    radius: Style.spacing.labelGap
    color: root.cursor ? Style.selectedFillFor(root.foreground, Commons.Color.accent)
      : root.hovered ? Style.hoverFillFor(root.foreground, Commons.Color.accent) : "transparent"
  }

  Row {
    anchors.fill: parent
    anchors.leftMargin: Style.space(6)
    anchors.rightMargin: Style.space(6)
    spacing: Style.space(10)

    Item {
      width: Style.space(34)
      height: Style.space(34)
      anchors.verticalCenter: parent.verticalCenter

      CoverArt {
        anchors.fill: parent
        visible: root.showCover && root.number < 0
        kima: root.kima
        coverId: root.item && root.item.cover ? String(root.item.cover) : ""
        glyph: root.glyph
        round: root.type === "artist"
        foreground: root.foreground
      }

      Text {
        anchors.centerIn: parent
        visible: !root.showCover || root.number >= 0
        textFormat: Text.PlainText
        text: root.current ? "\u{F040A}" : root.number >= 0 ? root.n(root.number) : root.glyph
        color: root.current ? Commons.Color.accent : root.muted
        font.family: Style.font.family
        font.pixelSize: root.number >= 0 && !root.current ? Style.font.bodySmall : Style.font.icon
      }
    }

    Column {
      anchors.verticalCenter: parent.verticalCenter
      width: parent.width - Style.space(34) - Style.space(10) * 2 - detailText.width - (heart.visible ? heart.width + Style.space(10) : 0)
      spacing: Style.space(1)

      Text {
        width: parent.width
        textFormat: Text.PlainText
        text: root.item ? String(root.item.title || "") : ""
        color: root.current ? Commons.Color.accent : root.foreground
        font.family: Style.font.family
        font.pixelSize: Style.font.body
        font.bold: root.current
        elide: Text.ElideRight
      }
      Text {
        width: parent.width
        visible: text !== ""
        textFormat: Text.PlainText
        text: root.subtitle
        color: root.muted
        font.family: Style.font.family
        font.pixelSize: Style.font.caption
        elide: Text.ElideRight
      }
    }

    Text {
      id: heart
      anchors.verticalCenter: parent.verticalCenter
      visible: root.type === "song" && !!root.kima && (root.kima.starRevision, root.kima.isStarred(root.item))
      textFormat: Text.PlainText
      text: "\u{F02D1}"
      color: Commons.Color.accent
      font.family: Style.font.family
      font.pixelSize: Style.font.bodySmall
    }

    Text {
      id: detailText
      anchors.verticalCenter: parent.verticalCenter
      textFormat: Text.PlainText
      text: root.detail
      color: root.muted
      font.family: Style.font.family
      font.pixelSize: Style.font.caption
    }
  }

  MouseArea {
    id: mouse
    anchors.fill: parent
    hoverEnabled: true
    cursorShape: Qt.PointingHandCursor
    acceptedButtons: Qt.LeftButton | Qt.RightButton
    onClicked: function(m) {
      if (m.button === Qt.RightButton) root.rightClicked()
      else root.clicked()
    }
  }
}
