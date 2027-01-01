import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import StreamerSuite
import "../components"

Item {
    id: page
    readonly property var dash: Backend.dashboard
    readonly property var s: dash.state
    // Bot Live Chat quick settings share the Bot Live Chat page's state, so an
    // edit here shows up there (and the other way round) at once.
    readonly property var chat: Backend.chat
    readonly property var cs: chat.state
    readonly property var choices: cs.choices || ({})
    property bool chatEditorOpen: true
    // Shortcuts (same list as the Shortcuts page) and phone mic buttons.
    readonly property var sc: Backend.shortcuts
    readonly property var shortcutItems: sc.state.items || []

    function pct(value) { return value < 0 ? "N/A" : Math.round(value) + "%" }

    // Voice picker for whichever provider is selected.
    function voiceKey() {
        switch (cs.voice_provider) {
        case "gtts": return "gtts_language"
        default: return "voice"
        }
    }
    function voiceChoices() {
        switch (cs.voice_provider) {
        case "gtts": return choices.gtts_languages || []
        default: return choices.edge_voices || []
        }
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0
        PageHeader {
            Layout.fillWidth: true
            title: "Dashboard"
            subtitle: "Live system performance and service controls at a glance."
        }
        Rectangle {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.leftMargin: Theme.pagePad
            Layout.rightMargin: Theme.pagePad
            Layout.bottomMargin: 16
            color: Theme.surface
            radius: Theme.radius
            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 10
                spacing: 8
                AppTabBar {
                    id: tabs
                    pageName: "dashboard"
                    Layout.alignment: Qt.AlignHCenter
                    tabs: ["Performance", "Logs"]
                }
                StackLayout {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    currentIndex: tabs.currentIndex

                    // ------------------------------------------- performance
                    ColumnLayout {
                        spacing: 8
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 10
                            StatCard { Layout.fillWidth: true; Layout.preferredWidth: 1; title: "P-CORE USAGE"; accent: "#28a745"
                                       value: page.pct(page.s.p_usage); detail: page.s.p_count || "--" }
                            StatCard { Layout.fillWidth: true; Layout.preferredWidth: 1; title: "E-CORE USAGE"; accent: "#17a2b8"
                                       value: page.pct(page.s.e_usage); detail: page.s.e_count || "--" }
                            StatCard { Layout.fillWidth: true; Layout.preferredWidth: 1; title: "RAM USAGE"; accent: "#f0ad4e"
                                       value: page.pct(page.s.ram_percent); detail: page.s.ram_detail || "--" }
                            StatCard { Layout.fillWidth: true; Layout.preferredWidth: 1; title: "GPU USAGE"; accent: "#c678dd"
                                       value: page.pct(page.s.gpu_percent); detail: page.s.gpu_detail || "--" }
                        }

                        // Master Control Panel
                        Rectangle {
                            Layout.fillWidth: true
                            implicitHeight: master.implicitHeight + 22
                            color: Theme.surfaceAlt
                            radius: Theme.radius
                            border.color: Theme.border
                            ColumnLayout {
                                id: master
                                anchors.fill: parent
                                anchors.margins: 11
                                RowLayout {
                                    Layout.fillWidth: true
                                    Layout.leftMargin: 8
                                    Layout.rightMargin: 8
                                    Text { text: Ui.tr("Master Control Panel"); color: Theme.text; font.bold: true; font.pixelSize: Theme.boldSize }
                                    Item { Layout.fillWidth: true }
                                    Text {
                                        text: Ui.tr(page.s.status || "IDLE")
                                        color: page.s.status === "RUNNING" ? Theme.success : Theme.muted
                                        font.bold: true; font.pixelSize: Theme.boldSize
                                    }
                                    Text { text: Ui.tr("SYSTEM STATUS"); color: Theme.muted; font.pixelSize: Theme.bodySize }
                                }
                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: 16
                                    AppButton {
                                        Layout.fillWidth: true
                                        implicitHeight: 42
                                        kind: page.s.tts_running ? "danger" : "success"
                                        label: page.s.tts_running ? "STOP BOT LIVE CHAT" : "START BOT LIVE CHAT"
                                        enabled: !page.s.tts_busy
                                        onClicked: page.dash.toggleTts()
                                    }
                                    AppButton {
                                        Layout.fillWidth: true
                                        implicitHeight: 42
                                        kind: page.s.opt_running ? "danger" : "cyan"
                                        label: page.s.opt_running ? "STOP OPTIMIZER" : "START OPTIMIZER"
                                        enabled: !page.s.opt_busy
                                        onClicked: page.dash.toggleOptimizer()
                                    }
                                }
                            }
                        }

                        // Bot Live Chat quick settings: edit the main options
                        // without leaving the Dashboard.
                        Rectangle {
                            Layout.fillWidth: true
                            implicitHeight: chatEditor.implicitHeight + 22
                            color: Theme.surfaceAlt
                            radius: Theme.radius
                            border.color: Theme.border
                            ColumnLayout {
                                id: chatEditor
                                anchors.fill: parent
                                anchors.margins: 11
                                spacing: 8
                                RowLayout {
                                    Layout.fillWidth: true
                                    Layout.leftMargin: 8
                                    Layout.rightMargin: 8
                                    Text { text: Ui.tr("Bot Live Chat Settings"); color: Theme.text; font.bold: true; font.pixelSize: Theme.boldSize }
                                    Text {
                                        visible: page.s.tts_running && page.chatEditorOpen
                                        text: Ui.tr("Voice changes apply now. Platform changes apply on the next start.")
                                        color: Theme.muted; font.pixelSize: Theme.smallSize
                                        elide: Text.ElideRight
                                        Layout.fillWidth: true
                                        leftPadding: 8
                                    }
                                    Item { Layout.fillWidth: true; visible: !(page.s.tts_running && page.chatEditorOpen) }
                                    AppButton {
                                        visible: page.chatEditorOpen
                                        implicitWidth: 130; implicitHeight: 30
                                        kind: "neutral"
                                        label: "More Settings"
                                        onClicked: Backend.showPage("chat")
                                    }
                                    AppButton {
                                        implicitWidth: 90; implicitHeight: 30
                                        kind: "neutral"
                                        label: page.chatEditorOpen ? "Hide" : "Edit"
                                        onClicked: page.chatEditorOpen = !page.chatEditorOpen
                                    }
                                }
                                RowLayout {
                                    visible: page.chatEditorOpen
                                    Layout.fillWidth: true
                                    spacing: 10
                                    Repeater {
                                        model: [
                                            { title: "YouTube Live", flag: "yt_enabled", key: "yt_video_id", hint: "Video ID or URL" },
                                            { title: "Twitch Chat", flag: "tw_enabled", key: "tw_channel", hint: "Channel Name" },
                                            { title: "TikTok Live", flag: "tk_enabled", key: "tk_username", hint: "@username" }
                                        ]
                                        delegate: ColumnLayout {
                                            required property var modelData
                                            Layout.fillWidth: true
                                            Layout.preferredWidth: 1
                                            spacing: 4
                                            AppCheckBox {
                                                label: modelData.title
                                                checked: page.cs[modelData.flag] === "True"
                                                onToggled: page.chat.set(modelData.flag, checked)
                                            }
                                            AppTextField {
                                                Layout.fillWidth: true
                                                hint: modelData.hint
                                                enabled: page.cs[modelData.flag] === "True"
                                                text: page.cs[modelData.key] || ""
                                                onTextEdited: page.chat.set(modelData.key, text)
                                            }
                                        }
                                    }
                                }
                                RowLayout {
                                    visible: page.chatEditorOpen
                                    Layout.fillWidth: true
                                    spacing: 10
                                    Text { text: Ui.tr("Provider:"); color: Theme.muted; font.pixelSize: Theme.smallSize }
                                    AppComboBox {
                                        implicitWidth: 110
                                        items: page.choices.providers || []
                                        currentKey: page.cs.voice_provider
                                        onPicked: function(key) { page.chat.set("voice_provider", key) }
                                    }
                                    Text { text: Ui.tr("Voice:"); color: Theme.muted; font.pixelSize: Theme.smallSize }
                                    AppComboBox {
                                        Layout.fillWidth: true
                                        Layout.maximumWidth: 240
                                        items: page.voiceChoices()
                                        currentKey: page.cs[page.voiceKey()]
                                        onPicked: function(key) { page.chat.set(page.voiceKey(), key) }
                                    }
                                    AppCheckBox { label: "Auto-Translate (TH)"; checked: page.cs.auto_translate === "True"
                                                  onToggled: page.chat.set("auto_translate", checked) }
                                    AppCheckBox { label: "Filter Profanity"; checked: page.cs.profanity_enabled === "True"
                                                  onToggled: page.chat.set("profanity_enabled", checked) }
                                    Item { Layout.fillWidth: true }
                                    Text {
                                        id: savedNote
                                        visible: savedTimer.running
                                        text: Ui.tr("Saved")
                                        color: Theme.success; font.pixelSize: Theme.smallSize; font.bold: true
                                        Timer { id: savedTimer; interval: 2000 }
                                    }
                                    AppButton {
                                        implicitWidth: 120; implicitHeight: 34
                                        kind: "success"
                                        label: "Save"
                                        onClicked: if (page.chat.save()) savedTimer.restart()
                                    }
                                }
                            }
                        }

                        // Shortcuts: one-click phone microphone (USB / Wi-Fi)
                        // and every saved shortcut, with "Add Shortcut" here.
                        Rectangle {
                            Layout.fillWidth: true
                            implicitHeight: shortcutPanel.implicitHeight + 22
                            color: Theme.surfaceAlt
                            radius: Theme.radius
                            border.color: Theme.border
                            ColumnLayout {
                                id: shortcutPanel
                                anchors.fill: parent
                                anchors.margins: 11
                                spacing: 8
                                RowLayout {
                                    Layout.fillWidth: true
                                    Layout.leftMargin: 8
                                    Layout.rightMargin: 8
                                    Text { text: Ui.tr("Shortcuts"); color: Theme.text; font.bold: true; font.pixelSize: Theme.boldSize }
                                    Text {
                                        Layout.fillWidth: true
                                        leftPadding: 8
                                        elide: Text.ElideRight
                                        text: Ui.tr("Phone Mic:") + " " + (page.s.mic_state || "—")
                                              + (page.s.mic_device ? "  ·  " + page.s.mic_device : "")
                                        color: page.s.mic_streaming ? Theme.success : page.s.mic_busy ? Theme.warning : Theme.muted
                                        font.pixelSize: Theme.smallSize
                                    }
                                    AppButton {
                                        implicitWidth: 110; implicitHeight: 30
                                        kind: "neutral"
                                        label: "Manage"
                                        onClicked: Backend.showPage("shortcuts")
                                    }
                                    AppButton {
                                        implicitWidth: 150; implicitHeight: 30
                                        label: "+ Add Shortcut"
                                        onClicked: { addForm.resetForm(); addPopup.open() }
                                    }
                                }
                                Flow {
                                    Layout.fillWidth: true
                                    spacing: 8
                                    AppButton {
                                        implicitHeight: 36
                                        kind: "success"
                                        label: "USB Mic"
                                        enabled: !page.s.mic_busy
                                        onClicked: page.sc.runAction("mic_usb")
                                    }
                                    AppButton {
                                        implicitHeight: 36
                                        kind: "cyan"
                                        label: "Wi-Fi Mic"
                                        enabled: !page.s.mic_busy
                                        onClicked: page.sc.runAction("mic_wifi")
                                    }
                                    AppButton {
                                        implicitHeight: 36
                                        kind: "danger"
                                        label: "Stop Mic"
                                        enabled: !!page.s.mic_active || !!page.s.mic_busy
                                        onClicked: page.sc.runAction("mic_stop")
                                    }
                                    Rectangle { width: 1; height: 36; color: Theme.border }
                                    // Spoken alerts of the phone systems; the System TTS panel has all of them.
                                    Repeater {
                                        model: Backend.systemTts.systems.slice(0, 5)
                                        delegate: AppButton {
                                            required property var modelData
                                            readonly property bool on: !!Backend.systemTts.state[modelData.key]
                                            implicitHeight: 36
                                            translate: false
                                            kind: on ? "success" : "neutral"
                                            label: "TTS " + Ui.tr(modelData.title) + Ui.tr(on ? ": on" : ": off")
                                            onClicked: Backend.systemTts.setOn(modelData.key, !on)
                                        }
                                    }
                                    Rectangle { width: 1; height: 36; color: Theme.border; visible: page.shortcutItems.length > 0 }
                                    Repeater {
                                        model: page.shortcutItems
                                        delegate: AppButton {
                                            required property var modelData
                                            implicitHeight: 36
                                            translate: false
                                            label: modelData.name
                                            kind: modelData.kind === "command" ? "cyan" : modelData.kind === "program" ? "success"
                                                : modelData.kind === "action" ? "neutral" : "primary"
                                            onClicked: page.sc.run(modelData.id)
                                        }
                                    }
                                }
                            }
                        }

                        RowLayout {
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            spacing: 10
                            // Top Programs (virtualized list, updated in place once per second)
                            Rectangle {
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                Layout.preferredWidth: 3
                                color: Theme.surfaceAlt
                                radius: Theme.radius
                                border.color: Theme.border
                                ColumnLayout {
                                    anchors.fill: parent
                                    anchors.margins: 10
                                    spacing: 6
                                    Text { text: Ui.tr("Top Programs"); color: Theme.text; font.bold: true; font.pixelSize: Theme.boldSize; leftPadding: 4 }
                                    Rectangle {
                                        Layout.fillWidth: true
                                        Layout.fillHeight: true
                                        color: Theme.input
                                        radius: Theme.radiusSmall
                                        border.color: Theme.border
                                        ListView {
                                            id: processList
                                            anchors.fill: parent
                                            anchors.margins: 8
                                            clip: true
                                            interactive: false
                                            model: page.dash.processModel
                                            header: Row {
                                                spacing: 0
                                                height: 22
                                                Repeater {
                                                    model: [["Program", 0.46], ["CPU", 0.14], ["RAM", 0.26], ["GPU", 0.14]]
                                                    Text {
                                                        required property var modelData
                                                        width: processList.width * modelData[1]
                                                        text: Ui.tr(modelData[0])
                                                        color: Theme.muted
                                                        font.family: Theme.monoFamily; font.pixelSize: 12; font.bold: true
                                                        horizontalAlignment: modelData[0] === "Program" ? Text.AlignLeft : Text.AlignRight
                                                    }
                                                }
                                            }
                                            delegate: Row {
                                                required property string name
                                                required property double cpu
                                                required property double ram
                                                required property int ramMb
                                                required property double gpu
                                                height: 20
                                                Text { width: processList.width * 0.46; text: name; elide: Text.ElideRight
                                                       color: Theme.text; font.family: Theme.monoFamily; font.pixelSize: 12 }
                                                Text { width: processList.width * 0.14; text: cpu.toFixed(1) + "%"; horizontalAlignment: Text.AlignRight
                                                       color: Theme.text; font.family: Theme.monoFamily; font.pixelSize: 12 }
                                                Text { width: processList.width * 0.26; text: ramMb + " MB (" + ram.toFixed(1) + "%)"; horizontalAlignment: Text.AlignRight
                                                       color: Theme.text; font.family: Theme.monoFamily; font.pixelSize: 12 }
                                                Text { width: processList.width * 0.14; text: gpu.toFixed(1) + "%"; horizontalAlignment: Text.AlignRight
                                                       color: Theme.text; font.family: Theme.monoFamily; font.pixelSize: 12 }
                                            }
                                            Text {
                                                anchors.centerIn: parent
                                                visible: processList.count === 0
                                                text: Ui.tr("Collecting performance data...")
                                                color: Theme.muted
                                            }
                                        }
                                    }
                                }
                            }
                            // Performance graph (CPU + RAM, last 60 s at 2 Hz)
                            Rectangle {
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                Layout.preferredWidth: 2
                                color: Theme.surfaceAlt
                                radius: Theme.radius
                                border.color: Theme.border
                                ColumnLayout {
                                    anchors.fill: parent
                                    anchors.margins: 10
                                    spacing: 6
                                    RowLayout {
                                        Text { text: Ui.tr("Performance"); color: Theme.text; font.bold: true; font.pixelSize: Theme.boldSize; leftPadding: 4 }
                                        Item { Layout.fillWidth: true }
                                        Rectangle { width: 10; height: 3; color: "#28a745" }
                                        Text { text: "CPU"; color: Theme.muted; font.pixelSize: Theme.smallSize }
                                        Rectangle { width: 10; height: 3; color: "#f0ad4e" }
                                        Text { text: "RAM"; color: Theme.muted; font.pixelSize: Theme.smallSize }
                                    }
                                    LineGraph {
                                        Layout.fillWidth: true
                                        Layout.fillHeight: true
                                        seriesA: page.dash.historyCpu
                                        seriesB: page.dash.historyRam
                                    }
                                }
                            }
                        }
                    }

                    // ------------------------------------------------- logs
                    ColumnLayout {
                        spacing: 8
                        AppTabBar {
                            id: logTabs
                            tabs: ["All Logs", "Bot Live Chat", "Optimizer"]
                        }
                        StackLayout {
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            currentIndex: logTabs.currentIndex
                            LogView { model: page.dash.logAll; monospace: false; onClearRequested: page.dash.clearLog("all") }
                            LogView { model: page.dash.logChat; monospace: false; onClearRequested: page.dash.clearLog("chat") }
                            LogView { model: page.dash.logOptimizer; monospace: false; onClearRequested: page.dash.clearLog("optimizer") }
                        }
                    }
                }
            }
        }
    }

    Popup {
        id: addPopup
        objectName: "addShortcutPopup"
        parent: Overlay.overlay
        anchors.centerIn: parent
        width: Math.min(680, parent ? parent.width - 40 : 680)
        modal: true
        focus: true
        padding: 18
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        background: Rectangle { color: Theme.surface; radius: Theme.radius; border.color: Theme.border }
        contentItem: Column {
            spacing: 8
            RowLayout {
                width: parent.width
                Item { Layout.fillWidth: true }
                AppButton { kind: "ghost"; implicitWidth: 36; implicitHeight: 30; translate: false; label: "✕"; onClicked: addPopup.close() }
            }
            ShortcutForm {
                id: addForm
                width: parent.width
                sc: page.sc
                onSaved: addPopup.close()
                onCancelled: addPopup.close()
            }
        }
    }
}
