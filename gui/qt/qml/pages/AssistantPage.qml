import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import StreamerSuite
import "../components"

// Ask a local AI (Ollama) and hear the answer with the Bot Live Chat voice.
Item {
    id: page
    readonly property var ai: Backend.assistant
    readonly property var s: ai.state
    readonly property var chatState: Backend.chat.state

    function voiceName() {
        var c = chatState
        var p = c.voice_provider || "edge"
        if (p === "gtts") return "gTTS (" + (c.gtts_language || "th") + ")"
        if (p === "gemini") return "Gemini - " + (c.gemini_voice || "")
        if (p === "openai") return "OpenAI - " + (c.openai_voice || "")
        return "Edge - " + (c.voice || "")
    }

    function send() {
        if (page.ai.ask(question.text))
            question.text = ""
    }

    Component.onCompleted: page.ai.refreshModels()
    onVisibleChanged: if (visible) { page.ai.refreshModels(); question.forceActiveFocus() }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0
        PageHeader {
            Layout.fillWidth: true
            title: "AI Assistant"
            subtitle: "Ask anything. The AI runs on this PC with Ollama and answers out loud."
        }

        ColumnLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.leftMargin: Theme.pagePad
            Layout.rightMargin: Theme.pagePad
            Layout.bottomMargin: Theme.pagePad
            spacing: 10

            Card {
                Layout.fillWidth: true
                RowLayout {
                    width: parent.width
                    spacing: 10
                    Text { text: Ui.tr("Model:"); color: Theme.muted; font.pixelSize: Theme.smallSize }
                    AppComboBox {
                        implicitWidth: 190
                        items: page.s.models && page.s.models.length ? page.s.models : [page.s.model]
                        currentKey: page.s.model
                        onPicked: function(key) { page.ai.setModel(key) }
                    }
                    AppButton { implicitWidth: 110; kind: "neutral"; label: "Refresh Models"
                                onClicked: page.ai.refreshModels() }
                    Item { Layout.fillWidth: true; height: 1 }
                    AppSwitch { label: "Read answers aloud"; checked: !!page.s.speak
                                onToggled: page.ai.setSpeak(checked) }
                    AppButton { implicitWidth: 90; kind: "ghost"; label: "Clear"
                                enabled: (page.s.messages || []).length > 0 || !!page.s.busy
                                onClicked: page.ai.clear() }
                }
                Note {
                    text: Ui.tr("Voice:") + " " + page.voiceName() + "  " + Ui.tr("(change it on the Bot Live Chat page)")
                          + (page.s.status ? "   •   " + page.s.status : "")
                }
            }

            Rectangle {
                Layout.fillWidth: true
                Layout.fillHeight: true
                color: Theme.surface
                radius: Theme.radius
                border.color: Theme.border

                Text {
                    anchors.centerIn: parent
                    width: parent.width - 80
                    visible: list.count === 0
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.WordWrap
                    color: Theme.muted
                    font.pixelSize: Theme.bodySize
                    text: Ui.tr("Ask a question below. Everything stays on this PC; only the voice provider you chose (for example Edge-TTS or gTTS) needs the internet.")
                }

                ListView {
                    id: list
                    anchors.fill: parent
                    anchors.margins: 12
                    clip: true
                    spacing: 10
                    model: page.s.messages || []
                    ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
                    onCountChanged: Qt.callLater(list.positionViewAtEnd)
                    delegate: Item {
                        required property var modelData
                        readonly property bool mine: modelData.role === "user"
                        width: ListView.view.width
                        height: bubble.height
                        Rectangle {
                            id: bubble
                            anchors.right: parent.mine ? parent.right : undefined
                            anchors.left: parent.mine ? undefined : parent.left
                            width: Math.min(body.implicitWidth + 24, parent.width * 0.82)
                            height: body.implicitHeight + 18
                            radius: Theme.radiusSmall
                            color: parent.mine ? Theme.accent : Theme.surfaceAlt
                            TextEdit {
                                id: body
                                x: 12; y: 9
                                width: Math.min(implicitWidth, list.width * 0.82 - 24)
                                readOnly: true
                                selectByMouse: true
                                wrapMode: TextEdit.Wrap
                                textFormat: TextEdit.PlainText
                                color: Theme.text
                                selectionColor: Theme.accentHover
                                font.family: Theme.fontFamily
                                font.pixelSize: Theme.bodySize
                                text: modelData.text || (page.s.busy ? "…" : "")
                            }
                        }
                    }
                }
                Connections {
                    target: page.ai
                    function onStateChanged() { Qt.callLater(list.positionViewAtEnd) }
                }
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                AppTextField {
                    id: question
                    Layout.fillWidth: true
                    hint: "Type a question, then press Enter or Ask"
                    enabled: !page.s.busy
                    onAccepted: page.send()
                }
                AppButton {
                    implicitWidth: 100
                    kind: "success"
                    label: page.s.busy ? "Thinking..." : "Ask"
                    enabled: !page.s.busy && question.text.trim().length > 0
                    onClicked: page.send()
                }
                AppButton {
                    implicitWidth: 90
                    kind: "danger"
                    label: "Stop"
                    enabled: !!page.s.busy || !!page.s.speaking
                    onClicked: page.ai.stop()
                }
            }
        }
    }
}
