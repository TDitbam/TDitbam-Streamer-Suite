import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import StreamerSuite

// Add / edit form for one shortcut. Used by the Shortcuts page and by the
// Dashboard's "Add Shortcut" popup. Empty editId = a new shortcut.
Column {
    id: form
    property var sc: Backend.shortcuts
    readonly property var s: sc.state
    property string editId: ""
    property string kind: "url"
    property string action: "mic_usb"
    property string formError: ""
    signal saved()
    signal cancelled()
    spacing: 8

    readonly property var kindChoices: [
        { key: "url", label: Ui.tr("Website") },
        { key: "program", label: Ui.tr("Program / file / folder") },
        { key: "command", label: Ui.tr("Command (cmd)") },
        { key: "action", label: Ui.tr("Streamer Suite action") }
    ]

    function actionLabel(key) {
        var list = form.s.actions || []
        for (var i = 0; i < list.length; ++i)
            if (list[i].key === key) return list[i].label
        return key
    }
    function resetForm() {
        editId = ""
        kind = "url"
        action = "mic_usb"
        formError = ""
        nameField.text = ""
        targetField.text = ""
        argsField.text = ""
        folderField.text = ""
        showWindow.checked = true
        hotkeyField.hotkey = ""
        hotkeyField.error = ""
        form.sc.clearPicked()
    }
    function edit(entry) {
        editId = entry.id
        kind = entry.kind
        formError = ""
        nameField.text = entry.name
        if (entry.kind === "action") {
            action = entry.target
            targetField.text = ""
        } else {
            targetField.text = entry.target
        }
        argsField.text = entry.args || ""
        folderField.text = entry.workdir || ""
        showWindow.checked = entry.show_window !== false
        hotkeyField.hotkey = entry.hotkey || ""
        hotkeyField.error = ""
    }
    function submit() {
        var name = nameField.text
        if (kind === "action" && !name.trim())
            name = actionLabel(action)
        var error = form.sc.save({
            id: editId, kind: kind, name: name,
            target: kind === "action" ? action : targetField.text,
            args: argsField.text, workdir: folderField.text, show_window: showWindow.checked,
            hotkey: hotkeyField.hotkey
        })
        if (error) {
            formError = error
        } else {
            resetForm()
            saved()
        }
    }

    Connections {
        target: form.sc
        // A picked file/folder is applied once, then cleared, so later
        // state updates never overwrite what the user typed.
        function onStateChanged() {
            if (!form.visible)
                return
            var picked = form.s.picked_path, folder = form.s.picked_folder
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
            form.sc.clearPicked()
        }
    }

    RowLayout {
        width: parent.width
        SectionHeading {
            Layout.fillWidth: true
            title: form.editId ? "Edit Shortcut" : "Add Shortcut"
            subtitle: form.kind === "url" ? "Opens in your default browser."
                    : form.kind === "program" ? "Starts a program, a .lnk shortcut, a file or a folder."
                    : form.kind === "command" ? "Runs in cmd.exe, like typing it in a Command Prompt."
                    : "Runs a Streamer Suite feature, such as the phone microphone."
        }
        AppComboBox {
            implicitWidth: 210
            items: form.kindChoices
            currentKey: form.kind
            onPicked: function(key) { form.kind = key; form.formError = "" }
        }
    }
    GridLayout {
        width: parent.width
        columns: 2
        columnSpacing: 10
        rowSpacing: 8

        Text { text: Ui.tr("Name:"); color: Theme.muted; font.pixelSize: Theme.smallSize }
        AppTextField {
            id: nameField
            Layout.fillWidth: true
            hint: form.kind === "action" ? "Optional" : "Button text, also used in cmd"
        }

        Text {
            text: form.kind === "url" ? Ui.tr("Website:") : form.kind === "program" ? Ui.tr("Program:")
                : form.kind === "command" ? Ui.tr("Command:") : Ui.tr("Action:")
            color: Theme.muted; font.pixelSize: Theme.smallSize
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: 6
            AppTextField {
                id: targetField
                visible: form.kind !== "action"
                Layout.fillWidth: true
                translateHint: form.kind !== "command"
                hint: form.kind === "url" ? "https://www.youtube.com"
                    : form.kind === "program" ? "C:\\Program Files\\obs-studio\\bin\\64bit\\obs64.exe"
                    : "ipconfig /flushdns"
                onAccepted: form.submit()
            }
            AppComboBox {
                visible: form.kind === "action"
                Layout.fillWidth: true
                items: form.s.actions || []
                currentKey: form.action
                onPicked: function(key) { form.action = key }
            }
            AppButton { visible: form.kind === "program"; kind: "neutral"; label: "Browse..."; onClicked: form.sc.browseProgram() }
        }

        Text { visible: form.kind === "program"; text: Ui.tr("Arguments:"); color: Theme.muted; font.pixelSize: Theme.smallSize }
        AppTextField { id: argsField; visible: form.kind === "program"; Layout.fillWidth: true; hint: "Optional" }

        Text { visible: form.kind === "program" || form.kind === "command"; text: Ui.tr("Working folder:"); color: Theme.muted; font.pixelSize: Theme.smallSize }
        RowLayout {
            visible: form.kind === "program" || form.kind === "command"
            Layout.fillWidth: true
            spacing: 6
            AppTextField { id: folderField; Layout.fillWidth: true; hint: "Optional" }
            AppButton { kind: "neutral"; label: "Browse..."; onClicked: form.sc.browseFolder() }
        }

        Text { text: Ui.tr("Keyboard keys:"); color: Theme.muted; font.pixelSize: Theme.smallSize }
        HotkeyField { id: hotkeyField; Layout.fillWidth: true; sc: form.sc }

        Item { visible: form.kind === "command"; width: 1; height: 1 }
        AppCheckBox {
            id: showWindow
            visible: form.kind === "command"
            checked: true
            label: "Show the command window (keeps it open to read the result)"
        }
    }
    Note { visible: hotkeyField.error !== ""; style: "danger"; text: hotkeyField.error }
    Note { visible: hotkeyField.hotkey !== "" || hotkeyField.capturing
           text: Ui.tr("The keys work in every program and game while Streamer Suite is open, also in the tray. Other programs no longer get this combination.") }
    Note { visible: form.kind === "action"; text: Ui.tr("Actions run inside the Streamer Suite window (not from cmd).") }
    Note { visible: form.formError !== ""; style: "danger"; text: form.formError }
    RowLayout {
        width: parent.width
        spacing: 8
        Item { Layout.fillWidth: true }
        AppButton {
            visible: form.editId !== ""; kind: "neutral"; label: "Cancel"
            onClicked: { form.resetForm(); form.cancelled() }
        }
        AppButton { kind: "success"; implicitWidth: 160; label: form.editId ? "Save Changes" : "Add Shortcut"; onClicked: form.submit() }
    }
}
