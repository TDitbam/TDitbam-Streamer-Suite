import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import StreamerSuite
import "../components"

// AI Assistant page, tab "Text to Voice": typed text becomes an MP3 clip.
ColumnLayout {
    id: tab
    readonly property var maker: Backend.voiceMaker
    readonly property var s: maker.state
    readonly property int length: input.text.trim().length
    spacing: 10
    onVisibleChanged: if (visible) { maker.refresh(); input.forceActiveFocus() }

    Card {
        Layout.fillWidth: true
        SectionHeading { title: "Text to Voice"; subtitle: "Type a text and make it a voice clip. Clips are kept as MP3 files, so playing them again needs no internet." }
        ScrollView {
            width: parent.width
            height: 120
            TextArea {
                id: input
                objectName: "voiceText"
                color: Theme.text
                placeholderText: Ui.tr("Type the text to speak here")
                placeholderTextColor: "#6B7482"
                wrapMode: TextEdit.Wrap
                textFormat: TextEdit.PlainText
                selectByMouse: true
                selectionColor: Theme.accent
                font.family: Theme.fontFamily
                font.pixelSize: Theme.bodySize
                background: Rectangle { color: Theme.input; radius: 8; border.color: input.activeFocus ? Theme.accent : Theme.border }
            }
        }
        RowLayout {
            width: parent.width
            spacing: 10
            Text { text: Ui.tr("Voice:"); color: Theme.muted; font.pixelSize: Theme.smallSize }
            AppComboBox { implicitWidth: 210; items: tab.maker.voices; currentKey: tab.s.voice; onPicked: function(key) { tab.maker.set("voice", key) } }
            Text { text: Ui.tr("Speaking speed:"); color: Theme.muted; font.pixelSize: Theme.smallSize; opacity: speed.enabled ? 1 : 0.5 }
            // gTTS has no speed setting.
            AppComboBox { id: speed; implicitWidth: 90; items: tab.maker.speeds; currentKey: enabled ? tab.s.speed : 0
                          enabled: String(tab.s.voice).indexOf("edge:") === 0; onPicked: function(key) { tab.maker.set("speed", key) } }
            Item { Layout.fillWidth: true }
            Text { text: tab.length + " / " + tab.maker.maxText; font.pixelSize: Theme.smallSize
                   color: tab.length > tab.maker.maxText ? Theme.danger : Theme.muted }
            AppButton { implicitWidth: 130; kind: "success"; label: tab.s.busy ? "Making..." : "Make voice"
                        enabled: !tab.s.busy && tab.length > 0 && tab.length <= tab.maker.maxText
                        onClicked: tab.maker.make(input.text) }
        }
        AppSwitch { label: "Also play into the microphone (VB-CABLE)"; checked: !!tab.s.to_mic; onToggled: tab.maker.set("to_mic", checked) }
        Note { visible: text !== ""; text: tab.s.status || ""; style: tab.s.status_style || "muted" }
    }

    Rectangle {
        Layout.fillWidth: true
        Layout.fillHeight: true
        color: Theme.surface
        radius: Theme.radius
        border.color: Theme.border
        ColumnLayout {
            anchors.fill: parent
            anchors.margins: 12
            spacing: 8
            RowLayout {
                Layout.fillWidth: true
                Text { Layout.fillWidth: true; text: Ui.tr("Voice clips") + " (" + clips.count + ")"; color: Theme.text; font.bold: true
                       font.family: Theme.fontFamily; font.pixelSize: Theme.sectionSize }
                AppButton { kind: "neutral"; label: "Open clip folder"; onClicked: tab.maker.openFolder() }
            }
            ListView {
                id: clips
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                spacing: 6
                model: tab.s.clips || []
                ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
                Text { anchors.centerIn: parent; visible: clips.count === 0; text: Ui.tr("No voice clips yet."); color: Theme.muted; font.pixelSize: Theme.bodySize }
                delegate: Rectangle {
                    id: row
                    required property var modelData
                    readonly property bool playing: tab.s.playing === modelData.name
                    width: ListView.view.width - 12
                    height: 54
                    radius: Theme.radiusSmall
                    color: Theme.surfaceAlt
                    RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: 12
                        anchors.rightMargin: 8
                        spacing: 6
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 2
                            Text { Layout.fillWidth: true; text: row.modelData.text.replace(/\s+/g, " "); textFormat: Text.PlainText; elide: Text.ElideRight
                                   color: Theme.text; font.family: Theme.fontFamily; font.pixelSize: Theme.bodySize }
                            Text { Layout.fillWidth: true; elide: Text.ElideRight; color: Theme.muted; font.pixelSize: Theme.smallSize
                                   text: row.modelData.voice + (row.modelData.speed ? "  •  " + row.modelData.speed : "") }
                        }
                        AppButton { implicitWidth: 76; kind: row.playing ? "danger" : "primary"; label: row.playing ? "Stop" : "Play clip"
                                    onClicked: row.playing ? tab.maker.stop() : tab.maker.play(row.modelData.name) }
                        AppButton { implicitWidth: 100; kind: "neutral"; label: "Save as..."; onClicked: tab.maker.saveAs(row.modelData.name) }
                        AppButton { implicitWidth: 72; kind: "ghost"; label: "Delete"; onClicked: tab.maker.remove(row.modelData.name) }
                    }
                }
            }
        }
    }
}
