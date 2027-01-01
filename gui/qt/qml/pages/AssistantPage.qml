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
        return "Edge - " + (c.voice || "")
    }

    function send() {
        if (page.ai.ask(question.text))
            question.text = ""
    }

    Component.onCompleted: page.ai.refreshModels()
    onVisibleChanged: if (visible) { page.ai.refreshModels(); if (tabs.currentIndex === 0) question.forceActiveFocus() }
    // A permission question is on the chat tab: show it.
    readonly property bool asking: !!s.permission
    onAskingChanged: if (asking) tabs.currentIndex = 0

    ColumnLayout {
        anchors.fill: parent
        spacing: 0
        PageHeader {
            Layout.fillWidth: true
            title: "AI Assistant"
            subtitle: "Ask anything. The AI runs on this PC with Ollama and answers out loud."
        }

        AppTabBar { id: tabs; pageName: "assistant"; objectName: "assistantTabs"; Layout.alignment: Qt.AlignHCenter; Layout.bottomMargin: 10
                    tabs: ["Chat with AI", "Text to Voice"] }

        VoiceMakerTab {
            visible: tabs.currentIndex === 1
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.leftMargin: Theme.pagePad
            Layout.rightMargin: Theme.pagePad
            Layout.bottomMargin: Theme.pagePad
        }

        ColumnLayout {
            visible: tabs.currentIndex === 0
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
                RowLayout {
                    width: parent.width
                    spacing: 18
                    AppSwitch { label: "Let the AI control the program"; checked: !!page.s.control
                                onToggled: page.ai.setControl(checked) }
                    AppSwitch { label: "Skip permission questions"; checked: !!page.s.skip_permission; enabled: !!page.s.control
                                onToggled: page.ai.setSkipPermission(checked) }
                    Item { Layout.fillWidth: true }
                }
                Note { visible: !!page.s.control && !!page.s.skip_permission; style: "warning"
                       text: "⚠ " + Ui.tr("Permission questions are off: the AI does what it understood at once.") }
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
                          + (page.s.control ? "\n\n" + Ui.tr("You can also give orders, for example: Remind me to drink water at 3 pm. Turn on the phone microphone over Wi-Fi. What is running now?") : "")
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
                        readonly property bool action: modelData.role === "action"  // what the program did
                        width: ListView.view.width
                        height: bubble.height
                        Rectangle {
                            id: bubble
                            anchors.right: parent.mine ? parent.right : undefined
                            anchors.left: parent.mine ? undefined : parent.left
                            width: Math.min(body.implicitWidth + 24, parent.width * 0.82)
                            height: body.implicitHeight + 18
                            radius: Theme.radiusSmall
                            color: parent.mine ? Theme.accent : parent.action ? "transparent" : Theme.surfaceAlt
                            border.width: parent.action ? 1 : 0
                            border.color: modelData.ok ? Theme.success : Theme.danger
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
                                text: (action ? (modelData.ok ? "✓ " : "✕ ") : "") + modelData.text || (page.s.busy ? "…" : "")
                            }
                        }
                    }
                }
                Connections {
                    target: page.ai
                    function onStateChanged() { Qt.callLater(list.positionViewAtEnd) }
                }
            }

            // Every action of the AI waits here for the user.
            Rectangle {
                visible: !!page.s.permission
                Layout.fillWidth: true
                implicitHeight: permission.implicitHeight + 24
                color: Theme.surface
                radius: Theme.radius
                border.width: 2
                border.color: Theme.warning
                ColumnLayout {
                    id: permission
                    x: 14; y: 12
                    width: parent.width - 28
                    spacing: 6
                    Text { text: Ui.tr("The AI wants to:"); color: Theme.muted; font.pixelSize: Theme.smallSize }
                    Text { Layout.fillWidth: true; text: page.s.permission ? page.s.permission.action : ""; textFormat: Text.PlainText
                           color: Theme.text; font.bold: true; font.pixelSize: Theme.sectionSize; wrapMode: Text.Wrap }
                    Text { Layout.fillWidth: true; text: "⚠ " + (page.s.permission ? page.s.permission.warning : ""); textFormat: Text.PlainText
                           color: Theme.warning; font.pixelSize: Theme.bodySize; wrapMode: Text.Wrap }
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 8
                        Item { Layout.fillWidth: true }
                        AppButton { implicitWidth: 130; kind: "neutral"; label: "Don't allow"; onClicked: page.ai.answerPermission(false) }
                        AppButton { implicitWidth: 130; kind: "success"; label: "Allow"; onClicked: page.ai.answerPermission(true) }
                    }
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
