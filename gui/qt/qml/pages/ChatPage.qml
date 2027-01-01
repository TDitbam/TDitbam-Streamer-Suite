import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import StreamerSuite
import "../components"

Item {
    id: page
    readonly property var chat: Backend.chat
    readonly property var s: chat.state
    readonly property var dash: Backend.dashboard.state
    readonly property var choices: s.choices || ({})

    component Field: ColumnLayout {
        property string title
        default property alias content: holder.data
        spacing: 3
        Layout.fillWidth: true
        Text { text: Ui.tr(parent.title); color: Theme.muted; font.pixelSize: Theme.smallSize }
        Item { id: holder; Layout.fillWidth: true; implicitHeight: Theme.controlHeight
               onChildrenChanged: { for (var i = 0; i < children.length; ++i) children[i].anchors.fill = holder } }
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0
        PageHeader { Layout.fillWidth: true; title: "Bot Live Chat"; subtitle: "Connect live chats and choose how messages are spoken." }
        Card {
            Layout.fillWidth: true
            Layout.leftMargin: Theme.pagePad
            Layout.rightMargin: Theme.pagePad
            padding: 12
            RowLayout {
                width: parent.width
                SectionHeading { Layout.fillWidth: true; title: "Engine Control"; subtitle: "Start or stop speech for every enabled platform." }
                AppButton {
                    implicitWidth: 210; implicitHeight: 42
                    kind: page.dash.tts_running ? "danger" : "success"
                    label: page.dash.tts_running ? "STOP BOT LIVE CHAT" : "START BOT LIVE CHAT"
                    enabled: !page.dash.tts_busy
                    onClicked: Backend.dashboard.toggleTts()
                }
            }
        }
        AppTabBar {
            id: tabs
            pageName: "chat"
            objectName: "chatTabs"
            Layout.alignment: Qt.AlignHCenter
            Layout.topMargin: 10
            Layout.bottomMargin: 10
            tabs: ["Connections", "Voice & Reading", "Translate & Filter", "Chat on Screen"]
        }
        StackLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            currentIndex: tabs.currentIndex

            ScrollPage {
                Card {
                    width: parent.width
                    SectionHeading { title: "Live Chat Connections"; subtitle: "Enable only the platforms you want Bot Live Chat to monitor." }
                    RowLayout {
                        width: parent.width
                        spacing: 10
                        Repeater {
                            model: [
                                { title: "YouTube Live", flag: "yt_enabled", key: "yt_video_id", hint: "Video ID or URL" },
                                { title: "Twitch Chat", flag: "tw_enabled", key: "tw_channel", hint: "Channel Name" },
                                { title: "TikTok Live", flag: "tk_enabled", key: "tk_username", hint: "@username" }
                            ]
                            delegate: Rectangle {
                                required property var modelData
                                Layout.fillWidth: true
                                Layout.preferredWidth: 1
                                color: Theme.surfaceAlt
                                radius: Theme.radiusSmall
                                implicitHeight: platformColumn.implicitHeight + 24
                                ColumnLayout {
                                    id: platformColumn
                                    anchors.fill: parent
                                    anchors.margins: 12
                                    Text { text: Ui.tr(modelData.title); color: Theme.text; font.bold: true; font.pixelSize: Theme.boldSize }
                                    AppCheckBox {
                                        label: "Enabled"
                                        checked: page.s[modelData.flag] === "True"
                                        onToggled: page.chat.set(modelData.flag, checked)
                                    }
                                    AppTextField {
                                        Layout.fillWidth: true
                                        hint: modelData.hint
                                        text: page.s[modelData.key] || ""
                                        onTextEdited: page.chat.set(modelData.key, text)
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
                    RowLayout {
                        width: parent.width
                        SectionHeading { Layout.fillWidth: true; title: "Read chat aloud"; subtitle: "Switch off to only read the chat on the screen yourself. The bot goes on collecting messages." }
                        AppSwitch { objectName: "readAloudSwitch"; checked: page.s.read_chat_aloud !== "False"
                                    onToggled: page.chat.set("read_chat_aloud", checked) }
                    }
                    RowLayout {
                        width: parent.width
                        visible: page.s.read_chat_aloud === "False" && !Backend.chatOverlay.state.enabled
                        spacing: 8
                        Note { Layout.fillWidth: true; text: Ui.tr("The chat is not shown anywhere yet.") }
                        AppButton { implicitWidth: 230; label: "Show chat on the game screen"; onClicked: Backend.chatOverlay.setEnabled(true) }
                    }
                }

                Card {
                    width: parent.width
                    RowLayout {
                        width: parent.width
                        SectionHeading { Layout.fillWidth: true; title: "Voice & Provider"; subtitle: "Provider-specific fields appear only when that provider is selected." }
                        AppComboBox {
                            implicitWidth: 150
                            items: page.choices.providers || []
                            currentKey: page.s.voice_provider
                            onPicked: function(key) { page.chat.set("voice_provider", key) }
                        }
                    }
                    Rectangle {
                        width: parent.width
                        color: Theme.surfaceAlt
                        radius: Theme.radiusSmall
                        implicitHeight: providerGrid.implicitHeight + 20
                        GridLayout {
                            id: providerGrid
                            x: 10; y: 10
                            width: parent.width - 20
                            columns: 1
                            columnSpacing: 12
                            rowSpacing: 6

                            // Edge-TTS
                            Field { visible: page.s.voice_provider === "edge" || !page.s.voice_provider; title: "Voice Model:"
                                AppComboBox { items: page.choices.edge_voices || []; currentKey: page.s.voice
                                              onPicked: function(key) { page.chat.set("voice", key) } } }
                            // gTTS
                            Field { visible: page.s.voice_provider === "gtts"; title: "gTTS Language:"
                                AppComboBox { items: page.choices.gtts_languages || []; currentKey: page.s.gtts_language
                                              onPicked: function(key) { page.chat.set("gtts_language", key) } } }
                        }
                    }
                }

                Card {
                    width: parent.width
                    SectionHeading { title: "Ask Before Reading"; subtitle: "A sound tells you that someone wrote. The message is read when you press the key." }
                    AppCheckBox { label: "Wait for my key before each message"; enabled: page.s.read_chat_aloud !== "False"; checked: page.s.ask_before_reading === "True"
                                  onToggled: page.chat.set("ask_before_reading", checked) }
                    ColumnLayout {
                        width: parent.width
                        visible: page.s.ask_before_reading === "True"
                        spacing: 6
                        Text { text: Ui.tr("Key to read the next message:"); color: Theme.muted; font.pixelSize: Theme.smallSize }
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 8
                            HotkeyField {
                                id: nextKey
                                Layout.fillWidth: true
                                readonly property string saved: page.s.next_key || ""
                                hotkey: saved
                                onHotkeyChanged: {
                                    if (hotkey === saved)
                                        return
                                    var problem = page.chat.setNextKey(hotkey)
                                    if (problem) {
                                        hotkey = saved
                                        error = problem
                                    }
                                }
                            }
                            AppButton { implicitWidth: 170; label: "Read next message"
                                        enabled: page.s.waiting > 0; onClicked: page.chat.playNext() }
                        }
                        Note { Layout.fillWidth: true; visible: nextKey.error !== ""; style: "danger"; text: nextKey.error }
                        Note { Layout.fillWidth: true; style: "danger"
                               visible: (Backend.shortcuts.state.refused_actions || []).indexOf("chat_next") >= 0
                               text: Ui.tr("Another program or shortcut uses this key. Choose another one.") }
                        Note { Layout.fillWidth: true; visible: !!page.dash.tts_running
                               text: Ui.tr("Messages waiting:") + " " + (page.s.waiting || 0) }
                        Note { Layout.fillWidth: true
                               text: Ui.tr("The key works in every program and game while the bot runs; other programs do not get it then. One press reads one message. The sound plays on the speakers only, not in the microphone.") }
                    }
                }
            }

            ScrollPage {
                Card {
                    width: parent.width
                    SectionHeading { title: "Speech Behavior"; subtitle: "Control translation, filtering, and speaking delay." }
                    Row {
                        spacing: 18
                        AppCheckBox { label: "Auto-Translate (TH)"; checked: page.s.auto_translate === "True"
                                      onToggled: page.chat.set("auto_translate", checked) }
                        AppCheckBox { label: "Filter Profanity"; checked: page.s.profanity_enabled === "True"
                                      onToggled: page.chat.set("profanity_enabled", checked) }
                    }
                    Rectangle {
                        width: parent.width
                        visible: page.s.auto_translate === "True"
                        color: Theme.surfaceAlt
                        radius: Theme.radiusSmall
                        implicitHeight: translateBox.implicitHeight + 20
                        ColumnLayout {
                            id: translateBox
                            x: 10; y: 10
                            width: parent.width - 20
                            spacing: 6
                            GridLayout {
                                Layout.fillWidth: true
                                columns: page.s.translate_provider === "ollama" ? 3 : 1
                                columnSpacing: 12
                                rowSpacing: 6
                                Field { title: "Translator:"
                                    AppComboBox { items: page.choices.translate_providers || []; currentKey: page.s.translate_provider
                                                  onPicked: function(key) {
                                                      page.chat.set("translate_provider", key)
                                                      if (key === "ollama") page.chat.refreshOllama()
                                                  } } }
                                Field { visible: page.s.translate_provider === "ollama"; title: "Ollama Model:"
                                    AppComboBox { items: page.s.ollama_models && page.s.ollama_models.length ? page.s.ollama_models : [page.s.ollama_model]
                                                  currentKey: page.s.ollama_model
                                                  onPicked: function(key) { page.chat.set("ollama_model", key) } } }
                                Field { visible: page.s.translate_provider === "ollama"; title: "Ollama Address:"
                                    AppTextField { text: page.s.ollama_url || ""; translateHint: false
                                                   onTextEdited: page.chat.set("ollama_url", text)
                                                   onCommitted: page.chat.refreshOllama() } }
                            }
                            RowLayout {
                                visible: page.s.translate_provider === "ollama"
                                Layout.fillWidth: true
                                spacing: 8
                                AppButton { implicitWidth: 130; kind: "neutral"; label: "Refresh Models"
                                            enabled: !page.s.ollama_busy; onClicked: page.chat.refreshOllama() }
                                AppButton { implicitWidth: 130; label: "Test Translation"
                                            enabled: !page.s.ollama_busy; onClicked: page.chat.testOllama() }
                                Note { Layout.fillWidth: true; text: page.s.ollama_status || "" }
                            }
                            Note {
                                visible: page.s.translate_provider === "ollama"
                                Layout.fillWidth: true
                                text: Ui.tr("Runs on this PC with Ollama (ollama.com): works without the internet and chat text never leaves the computer. Recommended model: ") + "qwen3.5:4b"
                            }
                        }
                    }
                    Flow {
                        width: parent.width
                        spacing: 8
                        Repeater {
                            model: [["Delay/Char:", "delay_per_char"], ["Max Delay:", "max_delay"],
                                    ["Speaker Change Delay (sec):", "speaker_change_delay"]]
                            delegate: Row {
                                required property var modelData
                                spacing: 6
                                Text { anchors.verticalCenter: parent.verticalCenter; text: Ui.tr(modelData[0]); color: Theme.muted; font.pixelSize: Theme.smallSize }
                                AppTextField { width: 80; text: page.s[modelData[1]] || ""
                                               onTextEdited: page.chat.set(modelData[1], text)
                                               onCommitted: page.chat.applyDelays() }
                                Item { width: 12; height: 1 }
                            }
                        }
                    }
                    Text { text: Ui.tr("Custom Message Filter (commas or new lines):"); color: Theme.muted; font.pixelSize: Theme.smallSize }
                    ScrollView {
                        width: parent.width
                        height: 82
                        TextArea {
                            text: page.s.filter_text || ""
                            color: Theme.text
                            wrapMode: TextEdit.Wrap
                            selectByMouse: true
                            font.pixelSize: Theme.bodySize
                            background: Rectangle { color: Theme.input; radius: 8; border.color: parent.activeFocus ? Theme.accent : Theme.border }
                            onTextChanged: if (activeFocus) page.chat.setFilterText(text)
                        }
                    }
                }
            }

            ScrollPage {
                Card {
                    id: overlayCard
                    readonly property var overlay: Backend.chatOverlay
                    readonly property var o: overlay.state
                    width: parent.width
                    SectionHeading { title: "Chat on Game Screen"; subtitle: "Shows every chat message on top of the game while the bot runs. Clicks go through to the game." }
                    AppSwitch { label: "Show chat on the game screen"; checked: !!overlayCard.o.enabled
                                onToggled: overlayCard.overlay.setEnabled(checked) }
                    ColumnLayout {
                        width: parent.width
                        visible: !!overlayCard.o.enabled
                        spacing: 8
                        RowLayout {
                            spacing: 8
                            AppButton { implicitWidth: 190; kind: overlayCard.o.moving ? "success" : "primary"
                                        label: overlayCard.o.moving ? "Done moving" : "Move / resize"
                                        onClicked: overlayCard.overlay.setMoving(!overlayCard.o.moving) }
                            AppButton { implicitWidth: 170; kind: "neutral"; label: "Show sample chat"
                                        onClicked: overlayCard.overlay.showSample() }
                            AppButton { implicitWidth: 150; kind: "neutral"; label: "Reset position"
                                        onClicked: overlayCard.overlay.resetPlace() }
                        }
                        GridLayout {
                            Layout.fillWidth: true
                            columns: 3
                            columnSpacing: 12
                            rowSpacing: 4
                            Repeater {
                                model: [["Text size", "font_size", 12, 40], ["Background darkness (%)", "opacity", 0, 100],
                                        ["Messages shown at most", "max_rows", 1, 20],
                                        ["Hide each message after (seconds, 0 = never)", "seconds", 0, 300]]
                                delegate: RowLayout {
                                    required property var modelData
                                    Layout.fillWidth: true
                                    Layout.columnSpan: 3
                                    spacing: 12
                                    Text { Layout.preferredWidth: 300; text: Ui.tr(modelData[0]); color: Theme.muted
                                           font.pixelSize: Theme.smallSize; wrapMode: Text.Wrap }
                                    AppSlider {
                                        Layout.fillWidth: true
                                        from: modelData[2]; to: modelData[3]
                                        stepSize: modelData[1] === "seconds" ? 5 : 1
                                        value: overlayCard.o[modelData[1]] || 0
                                        onMoved: pressed ? overlayCard.overlay.preview(modelData[1], value)
                                                         : overlayCard.overlay.set(modelData[1], value)
                                        onPressedChanged: if (!pressed) overlayCard.overlay.set(modelData[1], value)
                                    }
                                    Text { Layout.preferredWidth: 36; horizontalAlignment: Text.AlignRight
                                           text: overlayCard.o[modelData[1]]; color: Theme.text; font.pixelSize: Theme.smallSize }
                                }
                            }
                        }
                        Note { Layout.fillWidth: true
                               text: Ui.tr("Set the game to borderless or windowed mode; exclusive full screen hides it. OBS Game Capture does not record it, Display Capture does. Nothing is added to the game.") }
                    }
                }
            }
        }

        // Chat on Screen saves every change by itself.
        AppButton {
            visible: tabs.currentIndex !== 3
            Layout.fillWidth: true
            Layout.leftMargin: Theme.pagePad
            Layout.rightMargin: Theme.pagePad
            Layout.topMargin: 8
            Layout.bottomMargin: 12
            implicitHeight: 44
            kind: "success"
            label: "SAVE ALL SETTINGS"
            onClicked: page.chat.save()
        }
    }
}
