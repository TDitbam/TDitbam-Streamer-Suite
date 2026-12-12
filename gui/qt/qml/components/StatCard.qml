import QtQuick

Rectangle {
    property string title
    property string value: "0%"
    property string detail: "--"
    property color accent: Theme.accent
    color: Theme.surfaceAlt
    radius: Theme.radius
    border.width: 1
    border.color: Theme.border
    implicitHeight: col.implicitHeight + 18
    Column {
        id: col
        anchors.centerIn: parent
        width: parent.width - 16
        spacing: 1
        Text { width: parent.width; horizontalAlignment: Text.AlignHCenter; text: Ui.tr(parent.parent.title)
               color: Theme.text; font.family: Theme.fontFamily; font.pixelSize: Theme.bodySize; elide: Text.ElideRight }
        Text { width: parent.width; horizontalAlignment: Text.AlignHCenter; text: parent.parent.value
               color: parent.parent.accent; font.family: Theme.fontFamily; font.pixelSize: Theme.titleSize; font.bold: true }
        Text { width: parent.width; horizontalAlignment: Text.AlignHCenter; text: parent.parent.detail
               color: Theme.muted; font.family: Theme.fontFamily; font.pixelSize: Theme.smallSize; elide: Text.ElideRight }
    }
}
