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
    readonly property var clean: Backend.micCleaner
    readonly property var c: clean.state
    readonly property var phone: Backend.mobileMic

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

    // Loudness on a scale from -60 dB (empty) to 0 dB (full).
    component LevelBar: RowLayout {
        property string title
        property real level
        property color fill: Theme.accent
        width: parent ? parent.width : implicitWidth
        spacing: 10
        Text { Layout.preferredWidth: 150; text: Ui.tr(title); color: Theme.muted; font.pixelSize: Theme.smallSize }
        Rectangle {
            Layout.fillWidth: true
            implicitHeight: 10
            radius: 5
            color: Theme.surfaceAlt
            Rectangle {
                height: parent.height
                radius: 5
                color: fill
                width: parent.width * Math.max(0, Math.min(1, 1 + Math.log(Math.max(level, 0.001)) / Math.LN10 / 3))
            }
        }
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
            tabs: ["Speak", "Clean microphone", "Options", "How it works"]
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
                    SectionHeading { title: "Clean microphone"; subtitle: "Removes fans, keyboards, music and other people's voices from your microphone, on this PC. The clean voice goes into CABLE Input." }
                    RowLayout {
                        width: parent.width
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 1
                            Text { Layout.fillWidth: true; text: Ui.tr("Clean my microphone"); color: Theme.text; font.pixelSize: Theme.bodySize; wrapMode: Text.WordWrap }
                            Text { Layout.fillWidth: true; text: Ui.tr("Stays on after a restart. Uses little of the CPU."); color: Theme.muted; font.pixelSize: Theme.smallSize; wrapMode: Text.WordWrap }
                        }
                        AppSwitch { objectName: "cleanMicSwitch"; checked: !!page.c.on; onToggled: page.clean.setOn(checked) }
                    }
                    RowLayout {
                        width: parent.width
                        spacing: 8
                        Text { text: Ui.tr("Microphone"); color: Theme.text; font.pixelSize: Theme.bodySize }
                        AppComboBox {
                            Layout.fillWidth: true
                            items: page.c.mics || []
                            currentKey: page.c.mic
                            onPicked: function(key) { page.clean.setMic(key) }
                        }
                        AppButton { implicitWidth: 100; kind: "neutral"; label: "Refresh"; onClicked: page.clean.refresh() }
                    }
                    FilterOptions {
                        engine: page.c.engine || "hush"; strength: page.c.strength || "full"; boost: page.c.boost || 100
                        onEnginePicked: function(key) { page.clean.setEngine(key) }
                        onStrengthPicked: function(key) { page.clean.setStrength(key) }
                        onBoostPicked: function(percent) { page.clean.setBoost(percent) }
                    }
                    Note {
                        visible: page.c.status === "running"
                        style: "success"
                        text: Ui.tr("Working. Your voice arrives this much later:") + " " + page.c.latency_ms + " ms"
                    }
                    Note { visible: page.c.status === "starting"; text: Ui.tr("Starting...") }
                    Note { visible: page.c.status === "problem"; style: "warning"; text: page.c.problem || "" }
                    LevelBar { title: "Microphone"; level: page.c.level_in || 0; fill: Theme.muted }
                    LevelBar { title: "After cleaning"; level: page.c.level_out || 0 }
                }
                Card {
                    width: parent.width
                    SectionHeading { title: "Clean phone microphone"; subtitle: "Removes fans, keyboards, music and other people's voices from the phone microphone. The clean voice goes into CABLE Input." }
                    RowLayout {
                        width: parent.width
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 1
                            Text { Layout.fillWidth: true; text: Ui.tr("Clean the phone microphone"); color: Theme.text; font.pixelSize: Theme.bodySize; wrapMode: Text.WordWrap }
                            Text { Layout.fillWidth: true; text: Ui.tr("A running microphone restarts at once: the sound stops for about 2 seconds."); color: Theme.muted; font.pixelSize: Theme.smallSize; wrapMode: Text.WordWrap }
                        }
                        AppSwitch { objectName: "phoneFilterSwitch"; checked: !!page.phone.state.noise_filter; onToggled: page.phone.setNoiseFilter(checked) }
                    }
                    FilterOptions {
                        engine: page.phone.state.noise_engine || "hush"; strength: page.phone.state.noise_strength || "full"; boost: page.phone.state.mic_boost || 100
                        onEnginePicked: function(key) { page.phone.setNoiseEngine(key) }
                        onStrengthPicked: function(key) { page.phone.setNoiseStrength(key) }
                        onBoostPicked: function(percent) { page.phone.setMicBoost(percent) }
                    }
                    Note { visible: page.phone.state.filter_running === "on"; style: "success"; text: Ui.tr("The noise filter is working on the phone microphone.") }
                    Note { visible: page.phone.state.filter_running === "missing"; style: "warning"; text: Ui.tr("The noise filter is not installed. Install Streamer Suite again.") }
                }
                Card {
                    width: parent.width
                    SectionHeading { title: "How to use it" }
                    Note { text: Ui.tr("In Discord, OBS or a game, choose \"CABLE Output\" as the microphone, and turn off the noise removal there.") }
                    Note { text: Ui.tr("Loud music with singing may still be heard a little. Keep the microphone close to your mouth.") }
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
