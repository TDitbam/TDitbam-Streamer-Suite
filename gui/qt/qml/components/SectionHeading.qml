import QtQuick

Column {
    property string title
    property string subtitle
    property bool translate: true
    spacing: 2
    width: parent ? parent.width : implicitWidth
    Text {
        text: translate ? Ui.tr(parent.title) : parent.title
        color: Theme.text
        font.family: Theme.fontFamily
        font.pixelSize: Theme.sectionSize
        font.bold: true
        width: parent.width
        wrapMode: Text.WordWrap
    }
    Text {
        visible: parent.subtitle.length > 0
        text: translate ? Ui.tr(parent.subtitle) : parent.subtitle
        color: Theme.muted
        font.family: Theme.fontFamily
        font.pixelSize: Theme.smallSize
        width: parent.width
        wrapMode: Text.WordWrap
    }
}
