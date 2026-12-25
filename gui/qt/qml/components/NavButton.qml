import QtQuick
import QtQuick.Controls.Basic

Rectangle {
    id: nav
    property string page
    property string title
    property bool active: false
    property bool compact: false  // icon only; the title becomes a tooltip
    signal activated(string page)
    height: 42
    radius: 10
    color: active ? Theme.accent : (mouse.containsMouse ? Theme.surfaceHover : "transparent")
    Behavior on color { enabled: Ui.animations; ColorAnimation { duration: Ui.duration } }
    Image {
        anchors.verticalCenter: parent.verticalCenter
        x: nav.compact ? (parent.width - width) / 2 : 12
        width: 20; height: 20
        source: "../images/nav/" + nav.page + ".png"
        sourceSize.width: 96; sourceSize.height: 96
        smooth: true
        mipmap: true
        opacity: nav.active || mouse.containsMouse ? 1 : 0.7
    }
    ToolTip.visible: nav.compact && mouse.containsMouse
    ToolTip.delay: 300
    ToolTip.text: Ui.tr(nav.title)
    Text {
        anchors.verticalCenter: parent.verticalCenter
        x: 44
        width: parent.width - 50
        visible: !nav.compact
        text: Ui.tr(nav.title)
        color: Theme.text
        font.family: Theme.fontFamily
        font.pixelSize: Theme.bodySize
        font.bold: nav.active
        elide: Text.ElideRight
    }
    MouseArea {
        id: mouse
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        // Fire on press: navigation feels instant (no wait for release).
        onPressed: nav.activated(nav.page)
    }
    Accessible.role: Accessible.PageTab
    Accessible.name: Ui.tr(nav.title)
}
