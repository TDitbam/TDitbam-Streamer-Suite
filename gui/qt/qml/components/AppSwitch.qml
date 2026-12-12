import QtQuick
import QtQuick.Controls.Basic

Switch {
    id: control
    property string label: ""
    property bool translate: true
    text: translate ? Ui.tr(label) : label
    font.family: Theme.fontFamily
    font.pixelSize: Theme.bodySize
    spacing: 10
    indicator: Rectangle {
        implicitWidth: 40
        implicitHeight: 20
        x: control.leftPadding
        y: (control.height - height) / 2
        radius: 10
        color: control.checked ? Theme.accent : Theme.surfaceHover
        opacity: control.enabled ? 1 : 0.45
        border.color: control.checked ? Theme.accent : Theme.border
        Rectangle {
            width: 14; height: 14; radius: 7
            y: 3
            x: control.checked ? parent.width - width - 3 : 3
            color: Theme.text
            Behavior on x { enabled: Ui.animations; NumberAnimation { duration: Ui.duration } }
        }
    }
    contentItem: Text {
        text: control.text
        font: control.font
        color: control.enabled ? Theme.text : Theme.muted
        verticalAlignment: Text.AlignVCenter
        leftPadding: control.indicator.width + (control.text.length ? control.spacing : 0)
        wrapMode: Text.WordWrap
    }
}
