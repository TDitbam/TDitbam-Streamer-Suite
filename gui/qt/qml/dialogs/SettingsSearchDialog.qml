import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import StreamerSuite
import "../components"

// Type a few letters, then Enter or a click opens the page and tab of the setting.
Popup {
    id: dialog
    objectName: "settingsSearch"
    parent: Overlay.overlay
    x: parent ? Math.round((parent.width - width) / 2) : 0
    y: 70
    width: parent ? Math.min(640, parent.width - 80) : 640
    height: parent ? Math.min(560, parent.height - 120) : 560
    modal: true
    focus: true
    padding: 16
    background: Rectangle { color: Theme.surface; border.color: Theme.border; radius: Theme.radius }
    Overlay.modal: Rectangle { color: "#99000000" }

    property var results: []
    function choose(index) {
        if (index < 0 || index >= results.length)
            return
        var entry = results[index]
        close()
        Backend.search.go(entry.page, entry.tab, entry.text)
    }
    onOpened: { query.text = ""; query.forceActiveFocus() }

    Connections {
        target: Backend.search
        function onOpenRequested() { dialog.open() }
    }

    contentItem: ColumnLayout {
        spacing: 10
        AppTextField {
            id: query
            objectName: "settingsSearchText"
            Layout.fillWidth: true
            implicitHeight: 42
            hint: "Type a setting, for example: microphone, filter, shutdown"
            onTextChanged: { dialog.results = Backend.search.find(text); list.currentIndex = 0 }
            onAccepted: dialog.choose(list.currentIndex)
            Keys.onDownPressed: list.incrementCurrentIndex()
            Keys.onUpPressed: list.decrementCurrentIndex()
        }
        Note { visible: query.text.trim() !== "" && dialog.results.length === 0; text: Ui.tr("Nothing found. Try another word.") }
        ListView {
            id: list
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            spacing: 2
            model: dialog.results
            ScrollBar.vertical: ScrollBar {}
            delegate: Rectangle {
                required property int index
                required property var modelData
                width: list.width - 10
                height: 48
                radius: 8
                color: list.currentIndex === index ? Theme.surfaceHover : "transparent"
                Column {
                    x: 12
                    width: parent.width - 24
                    anchors.verticalCenter: parent.verticalCenter
                    Text { width: parent.width; elide: Text.ElideRight; text: modelData.title; textFormat: Text.PlainText; color: Theme.text
                           font.family: Theme.fontFamily; font.pixelSize: Theme.bodySize; font.bold: true }
                    Text { width: parent.width; elide: Text.ElideRight; text: modelData.place; textFormat: Text.PlainText; color: Theme.muted
                           font.family: Theme.fontFamily; font.pixelSize: Theme.smallSize }
                }
                MouseArea { anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                            onPositionChanged: list.currentIndex = index; onClicked: dialog.choose(index) }
            }
        }
    }
}
