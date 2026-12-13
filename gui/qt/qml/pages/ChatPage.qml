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
        property bool warning: false
        default property alias content: holder.data
        spacing: 3
        Layout.fillWidth: true
        Text { text: Ui.tr(parent.title); color: parent.warning ? Theme.warning : Theme.muted; font.pixelSize: Theme.smallSize }
        Item { id: holder; Layout.fillWidth: true; implicitHeight: Theme.controlHeight
               onChildrenChanged: { for (var i = 0; i < children.length; ++i) children[i].anchors.fill = holder } }
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0
        PageHeader { Layout.fillWidth: true; title: "Bot Live Chat"; subtitle: "Connect live chats and choose how messages are spoken." }
        ScrollPage {
            Layout.fillWidth: true
            Layout.fillHeight: true

            Card {
                width: parent.width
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
                        columns: page.s.voice_provider === "openai" ? 3 : page.s.voice_provider === "gemini" ? 2 : 1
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
                        // Gemini
                        Field { visible: page.s.voice_provider === "gemini"; title: "Gemini Voice:"
                            AppComboBox { items: page.choices.gemini_voices || []; currentKey: page.s.gemini_voice
                                          onPicked: function(key) { page.chat.set("gemini_voice", key) } } }
                        Field { visible: page.s.voice_provider === "gemini"; title: "Gemini Model:"
                            AppComboBox { items: page.choices.gemini_models || []; currentKey: page.s.gemini_model
                                          onPicked: function(key) { page.chat.set("gemini_model", key) } } }
                        Field { visible: page.s.voice_provider === "gemini"; title: "Gemini API Key (Experimental):"; warning: true
                            AppTextField { echoMode: TextInput.Password; hint: "GEMINI_API_KEY environment variable"; translateHint: false
                                           text: page.s.gemini_api_key || ""; onTextEdited: page.chat.set("gemini_api_key", text) } }
                        Field { visible: page.s.voice_provider === "gemini"; title: "Voice Style:"
                            AppTextField { text: page.s.gemini_style || ""; onTextEdited: page.chat.set("gemini_style", text) } }
                        // OpenAI
                        Field { visible: page.s.voice_provider === "openai"; title: "OpenAI Model:"
                            AppComboBox { items: page.choices.openai_models || []; currentKey: page.s.openai_model
                                          onPicked: function(key) { page.chat.set("openai_model", key) } } }
                        Field { visible: page.s.voice_provider === "openai"; title: "OpenAI Voice:"
                            AppComboBox { items: page.choices.openai_voices || []; currentKey: page.s.openai_voice
                                          onPicked: function(key) { page.chat.set("openai_voice", key) } } }
                        Field { visible: page.s.voice_provider === "openai"; title: "Speed (0.25-4.0):"
                            AppTextField { text: page.s.openai_speed || ""; onTextEdited: page.chat.set("openai_speed", text) } }
                        Field { visible: page.s.voice_provider === "openai"; title: "OpenAI API Key (Experimental):"; warning: true
                            AppTextField { echoMode: TextInput.Password; hint: "OPENAI_API_KEY environment variable"; translateHint: false
                                           text: page.s.openai_api_key || ""; onTextEdited: page.chat.set("openai_api_key", text) } }
                        Field { visible: page.s.voice_provider === "openai"; title: "OpenAI Voice Style:"; Layout.columnSpan: 2
                            AppTextField { text: page.s.openai_instructions || ""; onTextEdited: page.chat.set("openai_instructions", text) } }
                    }
                }
            }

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

            AppButton {
                width: parent.width
                implicitHeight: 44
                kind: "success"
                label: "SAVE ALL SETTINGS"
                onClicked: page.chat.save()
            }
        }
    }
}
