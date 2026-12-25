import QtQuick
import QtQuick.Layouts
import StreamerSuite

// Click, then press the keys. Esc stops without a change.
RowLayout {
    id: field
    property var sc: Backend.shortcuts
    property string hotkey: ""
    property string error: ""
    readonly property bool capturing: box.activeFocus && box.Window.active
    spacing: 6

    // The keys in use now must reach this field instead of running their shortcut.
    onCapturingChanged: sc.setCapturing(capturing)
    Component.onDestruction: if (capturing) sc.setCapturing(false)

    Rectangle {
        id: box
        objectName: "hotkeyBox"
        Layout.fillWidth: true
        implicitHeight: Theme.controlHeight
        radius: 8
        color: Theme.surfaceAlt
        border.color: field.capturing ? Theme.accent : Theme.border
        activeFocusOnTab: true
        Accessible.role: Accessible.Button
        Accessible.name: Ui.tr("Keyboard keys:") + " " + field.hotkey
        Text {
            anchors.fill: parent
            anchors.leftMargin: 10
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideRight
            text: field.capturing ? Ui.tr("Press the keys now, for example Ctrl+Alt+1 (Esc: cancel)")
                : field.hotkey || Ui.tr("Optional: click here, then press the keys")
            color: field.hotkey && !field.capturing ? Theme.text : Theme.muted
            font.family: Theme.fontFamily
            font.pixelSize: Theme.bodySize
        }
        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: box.forceActiveFocus() }
        Keys.onShortcutOverride: event => event.accepted = true
        Keys.onPressed: event => {
            event.accepted = true
            if (event.isAutoRepeat)
                return
            if (event.key === Qt.Key_Escape && event.modifiers === Qt.NoModifier) {
                box.focus = false
                return
            }
            var result = field.sc.readKeys(event.key, event.modifiers, event.nativeScanCode)
            field.error = result.error
            if (result.hotkey) {
                field.hotkey = result.hotkey
                box.focus = false
            }
        }
    }
    AppButton {
        visible: field.hotkey !== ""
        kind: "neutral"
        label: "Remove key"
        onClicked: { field.hotkey = ""; field.error = "" }
    }
}
