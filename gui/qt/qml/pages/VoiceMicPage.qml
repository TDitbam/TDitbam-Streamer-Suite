import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import StreamerSuite
import "../components"

// Text-to-speech into the virtual microphone (VB-CABLE "CABLE Input").
// Settings live with Bot Live Chat (same voice, same config section).
Item {
    id: page
    readonly property var chat: Backend.chat
    readonly property var s: chat.state

    function voiceName() {
        var p = s.voice_provider || "edge"
        if (p === "gtts") return "gTTS (" + (s.gtts_language || "th") + ")"
        return "Edge - " + (s.voice || "")
    }

    function speak() {
        if (page.chat.speakToMic(micText.text))
            micText.text = ""
    }

    onVisibleChanged: if (visible) page.chat.refreshCable()
    Component.onCompleted: page.chat.refreshCable()

    component SwitchLine: RowLayout {
        property string key
        property string title
        property string description
        width: parent ? parent.width : implicitWidth
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 1
            Text { Layout.fillWidth: true; text: Ui.tr(title); color: Theme.text; font.pixelSize: Theme.bodySize; wrapMode: Text.WordWrap }
            Text { Layout.fillWidth: true; text: Ui.tr(description); color: Theme.muted; font.pixelSize: Theme.smallSize; wrapMode: Text.WordWrap }
        }
        AppSwitch { checked: page.s[key] === "True"; onToggled: page.chat.set(key, checked) }
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0
        PageHeader {
            Layout.fillWidth: true
            title: "Voice to Mic"
            subtitle: "Speak into CABLE Input, so apps that use CABLE Output as the microphone (Discord, games) hear the voice."
        }
        AppTabBar {
            id: tabs
            pageName: "voicemic"
            Layout.alignment: Qt.AlignHCenter
            Layout.topMargin: 2
            Layout.bottomMargin: 10
            tabs: ["Speak", "Options", "How it works"]
        }
        StackLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            currentIndex: tabs.currentIndex

            ScrollPage {
                Card {
                    width: parent.width
                    visible: page.s.cable_found === false
                    SectionHeading { title: "VB-CABLE not found"; subtitle: "VB-CABLE (CABLE Input) was not found. Install VB-CABLE from the Phone page." }
                    AppButton {
                        implicitWidth: 220
                        label: "Open the Phone page"
                        onClicked: Backend.search.go("mobilemic", 2, "VB-CABLE Virtual Audio Driver")
                    }
                }
                Card {
                    width: parent.width
                    SectionHeading { title: "Speak a Message"; subtitle: "Type, then press Enter or Speak. Works even when Bot Live Chat is stopped." }
                    Note { text: Ui.tr("Voice:") + " " + page.voiceName() + "  " + Ui.tr("(change it on the Bot Live Chat page)") }
                    RowLayout {
                        width: parent.width
                        spacing: 8
                        AppTextField {
                            id: micText
                            Layout.fillWidth: true
                            hint: "Type here, then press Enter or Speak"
                            onAccepted: page.speak()
                        }
                        AppButton {
                            implicitWidth: 110
                            kind: "success"
                            label: "Speak"
                            enabled: micText.text.trim().length > 0
                            onClicked: page.speak()
                        }
                        AppButton {
                            implicitWidth: 90
                            kind: "danger"
                            label: "Stop"
                            enabled: !!page.s.mic_busy
                            onClicked: page.chat.stopMicSpeech()
                        }
                    }
                    Note {
                        visible: !!page.s.mic_busy
                        style: "success"
                        text: Ui.tr("Speaking into the microphone...")
                    }
                }
            }

            ScrollPage {
                Card {
                    width: parent.width
                    SectionHeading { title: "Options"; subtitle: "Saved at once." }
                    SwitchLine {
                        key: "tts_to_mic"
                        title: "Send chat voice into the microphone"
                        description: "Bot Live Chat messages are also spoken into CABLE Input."
                    }
                    Rectangle { width: parent.width; height: 1; color: Theme.border }
                    SwitchLine {
                        key: "tts_mic_monitor"
                        title: "Hear it on my speakers too"
                        description: "Off: the voice goes only into the microphone. Applies to chat voice and typed text."
                    }
                }
            }

            ScrollPage {
                Card {
                    width: parent.width
                    SectionHeading { title: "How it works" }
                    Note { text: Ui.tr("In Discord or a game, choose \"CABLE Output\" as the microphone. The phone microphone (Phone page) and this voice play together.") }
                    Note { text: Ui.tr("OBS \"Application Audio Capture\" of Streamer Suite also records this voice.") }
                }
            }
        }
    }
}
