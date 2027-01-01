import QtQuick
import QtQuick.Controls.Basic
import StreamerSuite

// Segmented tab bar. ``tabs`` is a list of English titles (translated here).
Rectangle {
    id: bar
    property var tabs: []
    property int currentIndex: 0
    property string pageName: ""  // set on a page's main bar: the settings search can open its tabs

    function openWanted() {
        var tab = pageName ? Backend.search.takeTab(pageName) : -1
        if (tab >= 0)
            currentIndex = tab
    }
    Component.onCompleted: openWanted()
    Connections {
        target: bar.pageName ? Backend.search : null
        function onTabWanted(page) { if (page === bar.pageName) bar.openWanted() }
    }
    color: Theme.surfaceAlt
    radius: 10
    implicitHeight: 38
    implicitWidth: row.implicitWidth + 8
    Row {
        id: row
        x: 4; y: 4
        spacing: 4
        Repeater {
            model: bar.tabs
            delegate: Rectangle {
                required property int index
                required property var modelData
                height: 30
                width: label.implicitWidth + 28
                radius: 7
                color: bar.currentIndex === index ? Theme.accent : (mouse.containsMouse ? Theme.surfaceHover : "transparent")
                Text {
                    id: label
                    anchors.centerIn: parent
                    text: Ui.tr(modelData)
                    color: Theme.text
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.bodySize
                    font.bold: bar.currentIndex === index
                }
                MouseArea {
                    id: mouse
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: bar.currentIndex = index
                }
            }
        }
    }
}
