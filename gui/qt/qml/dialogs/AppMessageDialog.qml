import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import StreamerSuite
import "../components"

// Non-blocking in-window message box. Requests are queued and answered
// through Backend.answerDialog(id, accepted).
Popup {
    id: dialog
    property var queue: []
    property int currentId: 0
    property string kind: "info"
    property string title: ""
    property string message: ""
    readonly property bool question: kind === "question" || kind === "warning"
    modal: true
    focus: true
    closePolicy: Popup.CloseOnEscape
    anchors.centerIn: Overlay.overlay
    width: Math.min(560, parent ? parent.width - 80 : 560)
    padding: 20

    function enqueue(id, kind, title, text) {
        queue.push({ id: id, kind: kind, title: title, text: text })
        if (!visible) showNext()
    }
    function showNext() {
        if (!queue.length) return
        var next = queue.shift()
        currentId = next.id; kind = next.kind; title = next.title; message = next.text
        open()
    }
    function answer(accepted) {
        var id = currentId
        currentId = 0
        close()
        Backend.answerDialog(id, accepted)
    }
    onClosed: {
        if (currentId !== 0) { var id = currentId; currentId = 0; Backend.answerDialog(id, false) }
        Qt.callLater(showNext)
    }

    background: Rectangle { color: Theme.surface; radius: Theme.radius; border.color: Theme.border }
    Overlay.modal: Rectangle { color: "#99000000" }

    contentItem: ColumnLayout {
        spacing: 14
        Text {
            text: dialog.title
            color: dialog.kind === "error" ? "#FF7B72" : dialog.kind === "warning" ? Theme.warning : Theme.text
            font.pixelSize: Theme.sectionSize
            font.bold: true
            Layout.fillWidth: true
            wrapMode: Text.WordWrap
        }
        Text {
            text: dialog.message
            color: Theme.text
            font.pixelSize: Theme.bodySize
            Layout.fillWidth: true
            wrapMode: Text.WordWrap
            textFormat: Text.PlainText
        }
        RowLayout {
            Layout.alignment: Qt.AlignRight
            spacing: 8
            AppButton { visible: dialog.question; kind: "neutral"; label: "No"; onClicked: dialog.answer(false) }
            AppButton {
                kind: dialog.kind === "warning" ? "danger" : "primary"
                label: dialog.question ? "Yes" : "OK"
                onClicked: dialog.answer(dialog.question)
                Component.onCompleted: forceActiveFocus()
            }
        }
    }
}
