import QtQuick

Rectangle {
    id: nav
    property string page
    property string title
    property bool active: false
    signal activated(string page)
    height: 42
    radius: 10
    color: active ? Theme.accent : (mouse.containsMouse ? Theme.surfaceHover : "transparent")
    Behavior on color { enabled: Ui.animations; ColorAnimation { duration: Ui.duration } }
    Text {
        anchors.verticalCenter: parent.verticalCenter
        x: 14
        width: parent.width - 20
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
