import QtQuick
import QtQuick.Layouts
import StreamerSuite

// One row per system: spoken alerts, and alerts into the microphone.
ColumnLayout {
    id: panel
    readonly property var tts: Backend.systemTts
    spacing: 8

    component Heading: Text {
        color: Theme.muted
        font.family: Theme.fontFamily
        font.pixelSize: Theme.smallSize
        horizontalAlignment: Text.AlignHCenter
    }

    RowLayout {
        Layout.fillWidth: true
        Item { Layout.fillWidth: true; implicitHeight: 1 }
        Heading { Layout.preferredWidth: 84; text: Ui.tr("Alert voice") }
        Heading { Layout.preferredWidth: 84; text: Ui.tr("Into the mic") }
    }
    Repeater {
        model: panel.tts.systems
        delegate: RowLayout {
            id: row
            required property var modelData
            Layout.fillWidth: true
            Text {
                Layout.fillWidth: true
                text: Ui.tr(row.modelData.title)
                color: Theme.text
                font.family: Theme.fontFamily
                font.pixelSize: Theme.bodySize
                elide: Text.ElideRight
            }
            Item {
                Layout.preferredWidth: 84
                implicitHeight: 28
                AppSwitch {
                    objectName: "tts_" + row.modelData.key
                    anchors.centerIn: parent
                    Accessible.name: Ui.tr(row.modelData.title) + ": " + Ui.tr("Alert voice")
                    checked: !!panel.tts.state[row.modelData.key]
                    onToggled: panel.tts.setOn(row.modelData.key, checked)
                }
            }
            Item {
                Layout.preferredWidth: 84
                implicitHeight: 28
                AppSwitch {
                    objectName: "tts_" + row.modelData.key + "_mic"
                    anchors.centerIn: parent
                    Accessible.name: Ui.tr(row.modelData.title) + ": " + Ui.tr("Into the mic")
                    // The microphone only gets what is spoken at all.
                    enabled: !!panel.tts.state[row.modelData.key]
                    checked: !!panel.tts.state[row.modelData.key + "_mic"]
                    onToggled: panel.tts.setMic(row.modelData.key, checked)
                }
            }
        }
    }
    RowLayout {
        Layout.fillWidth: true
        spacing: 8
        AppButton { Layout.fillWidth: true; implicitHeight: 32; kind: "neutral"; label: "Turn all alerts on"; onClicked: panel.tts.setAll(true) }
        AppButton { Layout.fillWidth: true; implicitHeight: 32; kind: "neutral"; label: "Turn all alerts off"; onClicked: panel.tts.setAll(false) }
    }
    RowLayout {
        Layout.fillWidth: true
        spacing: 8
        // The microphone only gets what is spoken at all.
        AppButton { objectName: "ttsAllMicOn"; Layout.fillWidth: true; implicitHeight: 32; kind: "neutral"; label: "All into the mic"; enabled: (panel.tts.state.on_count || 0) > 0; onClicked: panel.tts.setAllMic(true) }
        AppButton { objectName: "ttsAllMicOff"; Layout.fillWidth: true; implicitHeight: 32; kind: "neutral"; label: "None into the mic"; onClicked: panel.tts.setAllMic(false) }
    }
}
