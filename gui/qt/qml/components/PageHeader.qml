import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import StreamerSuite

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
        layoutDirection: Qt.RightToLeft
        // On every page: the spoken alerts, with switches for each system (not reminders).
        AppButton {
            id: ttsButton
            readonly property int on: Backend.systemTts.state.on_count || 0
            objectName: "systemTtsButton"
            implicitHeight: 32
            translate: false
            kind: on > 0 ? "success" : "neutral"
            label: "System TTS: " + (on > 0 ? on + "/" + Backend.systemTts.systems.length : Ui.tr("Off")) + " \u25be"
            // A press outside closes the panel first; that same click must not open it again.
            property bool wasOpen: false
            onPressed: wasOpen = ttsPanel.visible
            onClicked: wasOpen ? ttsPanel.close() : ttsPanel.open()
            Popup {
                id: ttsPanel
                objectName: "systemTtsPanel"
                x: ttsButton.width - width
                y: ttsButton.height + 6
                width: 400
                padding: 16
                closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutsideParent
                background: Rectangle { color: Theme.surface; border.color: Theme.border; radius: 10 }
                contentItem: SystemTtsSwitches {}
            }
        }
        // Chat messages read by the bot; System TTS has its own "Into the mic" switches.
        AppButton {
            readonly property bool on: Backend.chat.state.tts_to_mic === "True"
            objectName: "chatMicButton"
            implicitHeight: 32
            translate: false
            kind: on ? "success" : "neutral"
            label: Ui.tr("Chat into mic") + ": " + Ui.tr(on ? "On" : "Off")
            ToolTip.visible: hovered
            ToolTip.delay: 300
            ToolTip.text: Ui.tr("Bot Live Chat messages are also spoken into CABLE Input.")
            onClicked: Backend.chat.toggleMic()
        }
        AppButton {
            objectName: "searchButton"
            implicitHeight: 32
            kind: "neutral"
            label: "Search settings"
            ToolTip.visible: hovered
            ToolTip.delay: 300
            ToolTip.text: "Ctrl+F"
            onClicked: Backend.search.open()
        }
        // Also on every page while a reminder keeps repeating.
        AppButton {
            visible: !!Backend.reminders.state.ringing
            implicitHeight: 32
            kind: "danger"
            label: "Got it, stop reminding"
            onClicked: Backend.reminders.acknowledge()
        }
    }
}
