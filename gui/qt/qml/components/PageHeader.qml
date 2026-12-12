import QtQuick

Item {
    id: header
    property string title
    property string subtitle
    default property alias trailing: trailingRow.data
    implicitHeight: Math.max(texts.implicitHeight, trailingRow.implicitHeight) + 24
    Column {
        id: texts
        x: Theme.pagePad
        y: 16
        width: parent.width - Theme.pagePad * 2 - trailingRow.width
        spacing: 2
        Text {
            text: Ui.tr(header.title)
            color: Theme.text
            font.family: Theme.fontFamily
            font.pixelSize: Theme.titleSize
            font.bold: true
            width: parent.width
            elide: Text.ElideRight
        }
        Text {
            text: Ui.tr(header.subtitle)
            color: Theme.muted
            font.family: Theme.fontFamily
            font.pixelSize: Theme.smallSize
            width: parent.width
            wrapMode: Text.WordWrap
        }
    }
    Row {
        id: trailingRow
        anchors.right: parent.right
        anchors.rightMargin: Theme.pagePad
        y: 18
        spacing: 8
    }
}
