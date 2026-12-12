import QtQuick
import QtQuick.Controls.Basic

// Flat rounded button. ``kind``: primary | success | danger | cyan | neutral | ghost
Button {
    id: control
    property string kind: "primary"
    property bool translate: true
    property string label: ""
    readonly property color baseColor: kind === "success" ? Theme.success
        : kind === "danger" ? Theme.danger
        : kind === "cyan" ? Theme.cyan
        : kind === "neutral" ? Theme.surfaceHover
        : kind === "ghost" ? "transparent" : Theme.accent
    readonly property color hoverColor: kind === "success" ? Theme.successHover
        : kind === "danger" ? Theme.dangerHover
        : kind === "cyan" ? Theme.cyanHover
        : kind === "neutral" ? Theme.border
        : kind === "ghost" ? Theme.surfaceHover : Theme.accentHover
    text: translate ? Ui.tr(label) : label
    implicitHeight: Theme.controlHeight
    implicitWidth: Math.max(72, contentItem.implicitWidth + 28)
    font.family: Theme.fontFamily
    font.pixelSize: Theme.boldSize
    font.bold: true
    hoverEnabled: true
    focusPolicy: Qt.StrongFocus
    contentItem: Text {
        text: control.text
        font: control.font
        color: control.enabled ? Theme.text : Theme.muted
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
        wrapMode: Text.NoWrap
    }
    background: Rectangle {
        radius: 8
        color: !control.enabled ? Theme.surfaceAlt
            : control.down || control.hovered ? control.hoverColor : control.baseColor
        border.width: control.kind === "ghost" || control.visualFocus ? 1 : 0
        border.color: control.visualFocus ? Theme.accent : Theme.border
    }
}
