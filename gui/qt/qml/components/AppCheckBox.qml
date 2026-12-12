import QtQuick
import QtQuick.Controls.Basic

CheckBox {
    id: control
    property string label: ""
    property bool translate: true
    text: translate ? Ui.tr(label) : label
    font.family: Theme.fontFamily
    font.pixelSize: Theme.bodySize
    indicator: Rectangle {
        implicitWidth: 20; implicitHeight: 20
        x: control.leftPadding
        y: (control.height - height) / 2
        radius: 5
        color: control.checked ? Theme.accent : Theme.input
        border.color: control.checked ? Theme.accent : Theme.border
        opacity: control.enabled ? 1 : 0.45
        Text {
            anchors.centerIn: parent
            visible: control.checked
            text: "✓"
            color: Theme.text
            font.pixelSize: 14
            font.bold: true
        }
    }
    contentItem: Text {
        text: control.text
        font: control.font
        color: control.enabled ? Theme.text : Theme.muted
        verticalAlignment: Text.AlignVCenter
        leftPadding: control.indicator.width + control.spacing
        wrapMode: Text.WordWrap
    }
}
