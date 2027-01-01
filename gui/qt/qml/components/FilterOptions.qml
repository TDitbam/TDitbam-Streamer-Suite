import QtQuick
import QtQuick.Layouts

// Strength and volume of a microphone noise filter (computer or phone microphone).
ColumnLayout {
    id: control
    property string strength
    property int boost: 100
    signal strengthPicked(string key)
    signal boostPicked(real percent)
    width: parent ? parent.width : implicitWidth
    spacing: 6

    RowLayout {
        Layout.fillWidth: true
        spacing: 12
        Text { Layout.preferredWidth: 150; text: Ui.tr("Noise removal strength"); color: Theme.text; font.pixelSize: Theme.bodySize; wrapMode: Text.WordWrap }
        AppComboBox {
            objectName: "filterStrength"
            Layout.fillWidth: true
            items: [{ key: "full", label: Ui.tr("Full: removes the most") }, { key: "medium", label: Ui.tr("Medium") },
                    { key: "light", label: Ui.tr("Light: keeps some of the room") }, { key: "none", label: Ui.tr("None: only the volume boost") }]
            currentKey: control.strength
            onPicked: function(key) { control.strengthPicked(key) }
        }
    }
    RowLayout {
        Layout.fillWidth: true
        spacing: 12
        Text { Layout.preferredWidth: 150; text: Ui.tr("Microphone volume boost"); color: Theme.text; font.pixelSize: Theme.bodySize; wrapMode: Text.WordWrap }
        AppSlider {
            id: slider
            objectName: "filterBoost"
            Layout.fillWidth: true
            from: 100; to: 500; stepSize: 10
            value: control.boost
            onMoved: if (!pressed) control.boostPicked(value)
            onPressedChanged: if (!pressed) control.boostPicked(value)
        }
        Text { Layout.preferredWidth: 48; horizontalAlignment: Text.AlignRight; text: Math.round(slider.value) + "%"; color: Theme.text; font.pixelSize: Theme.bodySize }
    }
    Note { Layout.fillWidth: true; text: Ui.tr("Both work while the switch above is on, and change at once. Very loud sound is held back so it does not crackle. A high boost also makes leftover noise louder.") }
}
