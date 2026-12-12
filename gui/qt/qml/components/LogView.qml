import QtQuick
import QtQuick.Controls.Basic
import StreamerSuite

// Virtualized log viewer for a LogModel (only visible lines are created).
// Follows the end while the user is at the bottom; right-click to copy/clear.
Rectangle {
    id: view
    property var model
    property bool monospace: true
    property bool allowClear: true
    signal clearRequested()
    color: Theme.input
    radius: Theme.radiusSmall
    border.width: 1
    border.color: Theme.border
    clip: true

    ListView {
        id: list
        anchors.fill: parent
        anchors.margins: 8
        model: view.model
        boundsBehavior: Flickable.StopAtBounds
        reuseItems: true
        property bool follow: true
        onMovementEnded: follow = atYEnd
        onCountChanged: if (follow) Qt.callLater(positionViewAtEnd)
        onHeightChanged: if (follow) Qt.callLater(positionViewAtEnd)
        delegate: Text {
            required property string line
            width: ListView.view.width
            text: line
            color: Theme.text
            font.family: view.monospace ? Theme.monoFamily : Theme.fontFamily
            font.pixelSize: 12
            wrapMode: Text.WrapAnywhere
            textFormat: Text.PlainText
        }
        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
    }
    TapHandler {
        acceptedButtons: Qt.RightButton
        onTapped: menu.popup()
    }
    Menu {
        id: menu
        MenuItem { text: Ui.tr("Copy"); onTriggered: Backend.copyText(view.model ? view.model.text() : "") }
        MenuSeparator { visible: view.allowClear }
        MenuItem { visible: view.allowClear; height: visible ? implicitHeight : 0; text: Ui.tr("Clear All"); onTriggered: view.clearRequested() }
    }
}
