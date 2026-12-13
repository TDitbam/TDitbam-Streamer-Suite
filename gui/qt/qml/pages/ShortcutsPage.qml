import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import StreamerSuite
import "../components"

// Shortcut buttons: open a website, start a program or run a command.
// Saved in %APPDATA%\TDitbam-Streamer-Suite\shortcuts.json; each one can
// also be run from cmd: StreamerSuite.exe --shortcut "Name".
Item {
    id: page
    readonly property var sc: Backend.shortcuts
    readonly property var s: sc.state
    readonly property var items: s.items || []

    // The form: empty id = new shortcut.
    property string editId: ""
    property string kind: "url"
    property string formError: ""

    readonly property var kindChoices: [
        { key: "url", label: Ui.tr("Website") },
        { key: "program", label: Ui.tr("Program") },
        { key: "command", label: Ui.tr("Command (cmd)") }
    ]

    function kindLabel(k) {
        return k === "url" ? Ui.tr("Website") : k === "program" ? Ui.tr("Program") : Ui.tr("Command (cmd)")
    }
    function kindColor(k) {
        return k === "url" ? "#6CB6FF" : k === "program" ? Theme.success : Theme.warning
    }

    function resetForm() {
        editId = ""
        kind = "url"
        formError = ""
        nameField.text = ""
        targetField.text = ""
        argsField.text = ""
        folderField.text = ""
        showWindow.checked = true
        page.sc.clearPicked()
    }
    function edit(entry) {
        editId = entry.id
        kind = entry.kind
        formError = ""
        nameField.text = entry.name
        targetField.text = entry.target
        argsField.text = entry.args || ""
        folderField.text = entry.workdir || ""
        showWindow.checked = entry.show_window !== false
    }
    function submit() {
        var error = page.sc.save({
            id: editId, kind: kind, name: nameField.text, target: targetField.text,
            args: argsField.text, workdir: folderField.text, show_window: showWindow.checked
        })
        if (error) formError = error
        else resetForm()
    }

    Connections {
        target: page.sc
        // A picked file/folder is applied once, then cleared, so later
        // state updates never overwrite what the user typed.
        function onStateChanged() {
            var picked = page.s.picked_path, folder = page.s.picked_folder
            if (!picked && !folder)
                return
            if (picked) {
                targetField.text = picked
                if (!nameField.text) {
                    var base = picked.split(/[\\\/]/).pop()
                    nameField.text = base.replace(/\.[^.]+$/, "")
                }
            }
            if (folder)
                folderField.text = folder
            page.sc.clearPicked()
        }
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0
        PageHeader {
            Layout.fillWidth: true
            title: "Shortcuts"
            subtitle: "Buttons that open a website, start a program or run a command."
        }
        ScrollPage {
            Layout.fillWidth: true
            Layout.fillHeight: true

            // ------------------------------------------------ the buttons
            Card {
                width: parent.width
                SectionHeading { title: "My Shortcuts"; subtitle: "Click a shortcut to run it." }
                Note {
                    visible: page.items.length === 0
                    text: Ui.tr("No shortcuts yet. Add one below.")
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
                            border.width: page.editId === modelData.id ? 1 : 0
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
                                    kind: modelData.kind === "command" ? "cyan" : modelData.kind === "program" ? "success" : "primary"
                                    onClicked: page.sc.run(modelData.id)
                                }
                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: 6
                                    Text { text: page.kindLabel(modelData.kind); color: page.kindColor(modelData.kind); font.pixelSize: Theme.smallSize; font.bold: true }
                                    Text { Layout.fillWidth: true; text: modelData.target; color: Theme.muted; font.pixelSize: Theme.smallSize; elide: Text.ElideMiddle }
                                }
                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: 4
                                    AppButton { kind: "neutral"; implicitHeight: 30; label: "Edit"; onClicked: page.edit(modelData) }
                                    AppButton { kind: "neutral"; implicitHeight: 30; label: "Copy cmd"; onClicked: page.sc.copyCommand(modelData.command) }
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

            // ------------------------------------------------ add / edit
            Card {
                width: parent.width
                RowLayout {
                    width: parent.width
                    SectionHeading {
                        Layout.fillWidth: true
                        title: page.editId ? "Edit Shortcut" : "Add Shortcut"
                        subtitle: page.kind === "url" ? "Opens in your default browser."
                                : page.kind === "program" ? "Starts a program, a .lnk shortcut, a file or a folder."
                                : "Runs in cmd.exe, like typing it in a Command Prompt."
                    }
                    AppComboBox {
                        implicitWidth: 190
                        items: page.kindChoices
                        currentKey: page.kind
                        onPicked: function(key) { page.kind = key; page.formError = "" }
                    }
                }
                GridLayout {
                    width: parent.width
                    columns: 2
                    columnSpacing: 10
                    rowSpacing: 8

                    Text { text: Ui.tr("Name:"); color: Theme.muted; font.pixelSize: Theme.smallSize }
                    AppTextField { id: nameField; Layout.fillWidth: true; hint: "Button text, also used in cmd" }

                    Text {
                        text: page.kind === "url" ? Ui.tr("Website:") : page.kind === "program" ? Ui.tr("Program:") : Ui.tr("Command:")
                        color: Theme.muted; font.pixelSize: Theme.smallSize
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 6
                        AppTextField {
                            id: targetField
                            Layout.fillWidth: true
                            translateHint: page.kind !== "command"
                            hint: page.kind === "url" ? "https://www.youtube.com"
                                : page.kind === "program" ? "C:\\Program Files\\obs-studio\\bin\\64bit\\obs64.exe"
                                : "ipconfig /flushdns"
                            onAccepted: page.submit()
                        }
                        AppButton { visible: page.kind === "program"; kind: "neutral"; label: "Browse..."; onClicked: page.sc.browseProgram() }
                    }

                    Text { visible: page.kind === "program"; text: Ui.tr("Arguments:"); color: Theme.muted; font.pixelSize: Theme.smallSize }
                    AppTextField { id: argsField; visible: page.kind === "program"; Layout.fillWidth: true; hint: "Optional" }

                    Text { visible: page.kind !== "url"; text: Ui.tr("Working folder:"); color: Theme.muted; font.pixelSize: Theme.smallSize }
                    RowLayout {
                        visible: page.kind !== "url"
                        Layout.fillWidth: true
                        spacing: 6
                        AppTextField { id: folderField; Layout.fillWidth: true; hint: "Optional" }
                        AppButton { kind: "neutral"; label: "Browse..."; onClicked: page.sc.browseFolder() }
                    }

                    Item { visible: page.kind === "command"; width: 1; height: 1 }
                    AppCheckBox {
                        id: showWindow
                        visible: page.kind === "command"
                        checked: true
                        label: "Show the command window (keeps it open to read the result)"
                    }
                }
                Note { visible: page.formError !== ""; style: "danger"; text: page.formError }
                RowLayout {
                    width: parent.width
                    spacing: 8
                    Item { Layout.fillWidth: true }
                    AppButton { visible: page.editId !== ""; kind: "neutral"; label: "Cancel"; onClicked: page.resetForm() }
                    AppButton { kind: "success"; implicitWidth: 160; label: page.editId ? "Save Changes" : "Add Shortcut"; onClicked: page.submit() }
                }
            }

            // ------------------------------------------------ cmd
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
