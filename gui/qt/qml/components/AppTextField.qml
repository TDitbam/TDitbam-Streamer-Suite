import QtQuick
import QtQuick.Controls.Basic

// Text field with a Cut/Copy/Paste/Select All context menu.
// ``committed`` fires on Enter and on focus loss (like the Tk entries).
TextField {
    id: control
    property string hint: ""
    property bool translateHint: true
    signal committed()
    placeholderText: translateHint ? Ui.tr(hint) : hint
    placeholderTextColor: "#6B7482"
    color: Theme.text
    selectionColor: Theme.accent
    selectedTextColor: Theme.text
    font.family: Theme.fontFamily
    font.pixelSize: Theme.bodySize
    implicitHeight: Theme.controlHeight
    leftPadding: 10
    rightPadding: 10
    selectByMouse: true
    persistentSelection: true
    background: Rectangle {
        radius: 8
        color: control.enabled ? Theme.input : Theme.surfaceAlt
        border.width: 1
        border.color: control.activeFocus ? Theme.accent : Theme.border
    }
    onAccepted: committed()
    onActiveFocusChanged: if (!activeFocus) committed()
    TapHandler {
        acceptedButtons: Qt.RightButton
        onTapped: function(point) { menu.popup() }
    }
    Menu {
        id: menu
        MenuItem { text: Ui.tr("Cut"); enabled: !control.readOnly && control.selectedText.length > 0; onTriggered: control.cut() }
        MenuItem { text: Ui.tr("Copy"); enabled: control.selectedText.length > 0 && control.echoMode === TextInput.Normal; onTriggered: control.copy() }
        MenuItem { text: Ui.tr("Paste"); enabled: !control.readOnly && control.canPaste; onTriggered: control.paste() }
        MenuSeparator {}
        MenuItem { text: Ui.tr("Select All"); onTriggered: control.selectAll() }
    }
}
