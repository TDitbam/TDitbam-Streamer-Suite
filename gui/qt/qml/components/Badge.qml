import QtQuick

Rectangle {
    property string text
    property string style: "muted"
    color: Theme.styleBackground(style)
    radius: height / 2
    implicitHeight: 28
    implicitWidth: Math.max(100, label.implicitWidth + 28)
    Text {
        id: label
        anchors.centerIn: parent
        text: parent.text
        color: Theme.styleForeground(parent.style)
        font.family: Theme.fontFamily
        font.pixelSize: Theme.bodySize
        font.bold: true
    }
}
