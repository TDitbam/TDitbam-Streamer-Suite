import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import StreamerSuite
import "../components"

// Shortcut buttons: open a website, start a program, run a command or run a
// Streamer Suite action (phone mic USB / Wi-Fi...). The Dashboard shows them too.
// Saved in %APPDATA%\TDitbam-Streamer-Suite\shortcuts.json; each one can
// also be run from cmd: StreamerSuite.exe --shortcut "Name".
Item {
    id: page
    readonly property var sc: Backend.shortcuts
    readonly property var s: sc.state
    readonly property var items: s.items || []

    function kindLabel(k) {
        return k === "url" ? Ui.tr("Website") : k === "program" ? Ui.tr("Program")
             : k === "command" ? Ui.tr("Command (cmd)") : Ui.tr("Streamer Suite action")
    }
    function kindColor(k) {
        return k === "url" ? "#6CB6FF" : k === "program" ? Theme.success
             : k === "command" ? Theme.warning : "#c678dd"
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0
        PageHeader {
            Layout.fillWidth: true
            title: "Shortcuts"
            subtitle: "Buttons that open a website, start a program, run a command or a Streamer Suite action."
        }
        AppTabBar {
            id: tabs
            pageName: "shortcuts"
            Layout.alignment: Qt.AlignHCenter
            Layout.topMargin: 2
            Layout.bottomMargin: 10
            tabs: ["My Shortcuts", "Add / Edit", "Keys for every system", "Run from cmd"]
        }
        StackLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            currentIndex: tabs.currentIndex

            ScrollPage {
                Card {
                    width: parent.width
                    SectionHeading { title: "My Shortcuts"; subtitle: "Click a shortcut or press its keyboard keys to run it." }
                    Note {
                        visible: page.items.length === 0
                        text: Ui.tr("No shortcuts yet. Add one on the Add / Edit tab.")
                    }
                    Flow {
                        width: parent.width
                        spacing: 10
                        Repeater {
                            model: page.items
                            delegate: Rectangle {
                                required property var modelData
                                required property int index
                                width: parent.width >= 780 ? (parent.width - 10) / 2 : parent.width
                                height: tile.implicitHeight + 20
                                radius: Theme.radiusSmall
                                color: Theme.surfaceAlt
                                border.width: form.editId === modelData.id ? 1 : 0
                                border.color: Theme.accent
                                ColumnLayout {
                                    id: tile
                                    x: 10; y: 10
                                    width: parent.width - 20
                                    spacing: 6
                                    AppButton {
                                        Layout.fillWidth: true
                                        implicitHeight: 42
                                        translate: false
                                        label: "▶  " + modelData.name
                                        kind: modelData.kind === "command" ? "cyan" : modelData.kind === "program" ? "success"
                                            : modelData.kind === "action" ? "neutral" : "primary"
                                        onClicked: page.sc.run(modelData.id)
                                    }
                                    RowLayout {
                                        Layout.fillWidth: true
                                        spacing: 6
                                        Text { text: page.kindLabel(modelData.kind); color: page.kindColor(modelData.kind); font.pixelSize: Theme.smallSize; font.bold: true }
                                        Text { Layout.fillWidth: true; text: modelData.kind === "action" ? form.actionLabel(modelData.target) : modelData.target; color: Theme.muted; font.pixelSize: Theme.smallSize; elide: Text.ElideMiddle }
                                        Text { visible: !!modelData.hotkey; text: "⌨ " + modelData.hotkey; font.pixelSize: Theme.smallSize; font.bold: true
                                               color: modelData.hotkey_refused ? Theme.danger : Theme.text }
                                    }
                                    Note { Layout.fillWidth: true; visible: !!modelData.hotkey_refused; style: "danger"
                                           text: Ui.tr("Another program uses these keys. Choose others with Edit.") }
                                    RowLayout {
                                        Layout.fillWidth: true
                                        spacing: 4
                                        AppButton { kind: "neutral"; implicitHeight: 30; label: "Edit"; onClicked: { form.edit(modelData); tabs.currentIndex = 1 } }
                                        AppButton { visible: modelData.kind !== "action"; kind: "neutral"; implicitHeight: 30; label: "Copy cmd"; onClicked: page.sc.copyCommand(modelData.command) }
                                        AppButton { kind: "ghost"; implicitHeight: 30; implicitWidth: 34; translate: false; label: "◀"
                                                    enabled: index > 0; onClicked: page.sc.move(modelData.id, -1) }
                                        AppButton { kind: "ghost"; implicitHeight: 30; implicitWidth: 34; translate: false; label: "▶"
                                                    enabled: index < page.items.length - 1; onClicked: page.sc.move(modelData.id, 1) }
                                        Item { Layout.fillWidth: true }
                                        AppButton { kind: "danger"; implicitHeight: 30; label: "Delete"; onClicked: page.sc.confirmRemove(modelData.id) }
                                    }
                                }
                            }
                        }
                    }
                }
            }

            ScrollPage {
                Card {
                    width: parent.width
                    ShortcutForm { id: form; width: parent.width; sc: page.sc
                                   onSaved: tabs.currentIndex = 0; onCancelled: tabs.currentIndex = 0 }
                }
            }

            ScrollPage {
                Card {
                    width: parent.width
                    SectionHeading { title: "Keys for every system"; subtitle: "Click a box and press the keys. They work in every program and game while Streamer Suite is open. Saved at once." }
                    Repeater {
                        model: (page.s.key_rows || []).length  // a count: rows must survive every change while keys are read
                        delegate: ColumnLayout {
                            id: keyRow
                            required property int index
                            readonly property var row: page.s.key_rows[index] || ({})
                            readonly property string saved: row.hotkey || ""
                            property string problem: ""
                            width: parent ? parent.width : 0
                            spacing: 2
                            onSavedChanged: keys.hotkey = saved
                            Component.onCompleted: keys.hotkey = saved
                            Text { visible: !!keyRow.row.group; Layout.topMargin: 10; text: Ui.tr(keyRow.row.group); color: Theme.muted
                                   font.bold: true; font.pixelSize: Theme.smallSize }
                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 12
                                Text { Layout.fillWidth: true; Layout.preferredWidth: 1; text: keyRow.row.label || ""; color: Theme.text
                                       font.pixelSize: Theme.bodySize; wrapMode: Text.Wrap }
                                HotkeyField {
                                    Layout.fillWidth: true
                                    Layout.preferredWidth: 1
                                    id: keys
                                    objectName: "systemKeys"
                                    onCapturingChanged: if (capturing) keyRow.problem = ""
                                    onHotkeyChanged: {
                                        if (hotkey === keyRow.saved)
                                            return
                                        keyRow.problem = page.sc.setActionKey(keyRow.row.key, hotkey)
                                        if (keyRow.problem)
                                            hotkey = keyRow.saved
                                    }
                                    onErrorChanged: keyRow.problem = error
                                }
                            }
                            Note { Layout.fillWidth: true; visible: text !== ""; style: "danger"
                                   text: keyRow.problem || (keyRow.row.refused ? Ui.tr("Another program or shortcut uses this key. Choose another one.") : "") }
                        }
                    }
                }
            }

            ScrollPage {
                Card {
                    width: parent.width
                    SectionHeading { title: "Run from cmd"; subtitle: "Every shortcut can run without opening the window, even while Streamer Suite is running." }
                    Note { text: Ui.tr("Use \"Copy cmd\" on a shortcut, or list them all with:") }
                    RowLayout {
                        width: parent.width
                        spacing: 8
                        AppTextField { Layout.fillWidth: true; readOnly: true; text: page.s.list_command || "" }
                        AppButton { kind: "neutral"; label: "Copy"; onClicked: page.sc.copyCommand(page.s.list_command) }
                    }
                }
            }
        }
    }
}
