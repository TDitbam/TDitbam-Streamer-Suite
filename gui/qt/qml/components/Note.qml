import QtQuick

Text {
    property string style: "muted"
    color: Theme.styleColor(style)
    font.family: Theme.fontFamily
    font.pixelSize: Theme.smallSize
    wrapMode: Text.WordWrap
    width: parent ? parent.width : implicitWidth
    textFormat: Text.PlainText
}
