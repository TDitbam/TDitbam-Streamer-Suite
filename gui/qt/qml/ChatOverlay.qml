import QtQuick
import QtQuick.Window
import StreamerSuite
import "components"

// Live chat over the game. It never takes the keyboard, and the mouse goes
// through to the game except while the user moves the window.
Window {
    id: overlay
    readonly property var s: Backend.chatOverlay.state
    readonly property bool moving: !!s.moving
    readonly property var rows: s.rows || []

    title: "Streamer Suite Chat Overlay"
    color: "transparent"
    minimumWidth: 200
    minimumHeight: 120
    flags: Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus
           | Qt.NoDropShadowWindowHint | (moving ? 0 : Qt.WindowTransparentForInput)
    // Hidden while there is nothing to read, so the game has the screen alone.
    visible: moving || rows.length > 0

    Rectangle {
        anchors.fill: parent
        visible: overlay.moving
        color: "#66101828"
        border.color: Theme.accent
        border.width: 2
        radius: 8
        MouseArea {
            anchors.fill: parent
            cursorShape: Qt.SizeAllCursor
            onPressed: overlay.startSystemMove()
        }
    }

    Item {
        anchors.fill: parent
        anchors.margins: 8
        clip: true
        Column {
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            spacing: 4
            Repeater {
                model: overlay.rows
                delegate: Rectangle {
                    required property string modelData
                    width: Math.min(parent.width, line.implicitWidth + 20)
                    height: line.height + 8
                    radius: 8
                    color: Qt.rgba(0, 0, 0, (overlay.s.opacity || 0) / 100)
                    Text {
                        id: line
                        x: 10; y: 4
                        width: overlay.width - 36
                        text: parent.modelData
                        textFormat: Text.StyledText
                        wrapMode: Text.Wrap
                        color: "white"
                        style: Text.Outline
                        styleColor: "#CC000000"
                        font.family: Theme.fontFamily
                        font.pixelSize: overlay.s.font_size || 18
                    }
                }
            }
        }
    }

    Text {
        visible: overlay.moving
        x: 12; y: 10
        width: parent.width - 24
        wrapMode: Text.Wrap
        text: Ui.tr("Drag to move. Drag the corner to resize.")
        color: Theme.text
        font.pixelSize: Theme.smallSize
    }

    Rectangle {
        visible: overlay.moving
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        width: 22; height: 22
        radius: 6
        color: Theme.accent
        MouseArea {
            anchors.fill: parent
            cursorShape: Qt.SizeFDiagCursor
            onPressed: overlay.startSystemResize(Qt.RightEdge | Qt.BottomEdge)
        }
    }
}
