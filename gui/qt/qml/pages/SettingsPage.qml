import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import StreamerSuite
import "../components"

Item {
    id: page
    readonly property var st: Backend.settings
    readonly property var s: st.state

    component SwitchRow: ColumnLayout {
        property string title
        property string description
        property string key
        property bool last: false
        property var source: page.s
        property var save: on => page.st.set(key, on)
        // Rows sit in a Card's Column (not a layout): take its full width so
        // every switch lines up on the right edge.
        width: parent ? parent.width : implicitWidth
        spacing: 8
        RowLayout {
            Layout.fillWidth: true
            Layout.topMargin: 8
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 1
                Text { Layout.fillWidth: true; text: Ui.tr(title); color: Theme.text; font.pixelSize: Theme.bodySize; wrapMode: Text.WordWrap }
                Text { Layout.fillWidth: true; text: Ui.tr(description); color: Theme.muted; font.pixelSize: Theme.smallSize; wrapMode: Text.WordWrap }
            }
            AppSwitch { checked: !!source[key]; onToggled: save(checked) }
        }
        Rectangle { visible: !last; Layout.fillWidth: true; height: 1; color: Theme.border }
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0
        PageHeader { Layout.fillWidth: true; title: "App Settings"; subtitle: "Personalize language, startup behavior, and Windows integration." }
        ScrollPage {
            Layout.fillWidth: true
            Layout.fillHeight: true

            Card {
                width: parent.width
                SectionHeading { title: "Language & Interface"; subtitle: "Language changes are applied immediately without restarting." }
                RowLayout {
                    width: parent.width
                    Text { Layout.fillWidth: true; text: Ui.tr("Language:"); color: Theme.text }
                    AppComboBox { implicitWidth: 170; items: Backend.languageChoices().map(function(c) { return { key: c.code, label: c.name } })
                                  currentKey: Backend.language; onPicked: function(key) { Backend.setLanguage(key) } }
                }
                SwitchRow { key: "ui_animations"; title: "Interface animations"; last: true
                            description: "Short transitions for buttons and switches. Turn off for the lowest CPU/GPU use." }
            }

            Card {
                width: parent.width
                SectionHeading { title: "Startup & Background"; subtitle: "Choose how Streamer Suite behaves when Windows or the app starts." }
                SwitchRow { key: "start_minimized"; title: "Start Minimized to System Tray"; description: "Open quietly in the tray instead of showing the main window." }
                SwitchRow { key: "minimize_to_tray"; title: "Minimize to System Tray"; description: "Closing the window keeps Streamer Suite running in the tray." }
                SwitchRow { key: "run_on_startup"; title: "Run on Windows Startup via Task Scheduler"; description: "Launch automatically after you sign in to Windows." }
                SwitchRow { key: "auto_start_optimizer"; title: "Auto Start Optimizer after app launch"; description: "Start optimization automatically when Streamer Suite is ready." }
                SwitchRow { key: "run_as_admin"; title: "Always run as administrator"; description: "Start with admin rights every time. Off: Streamer Suite asks only when a feature needs them (Optimizer, CPU Stability, Windows startup)." }
                SwitchRow { key: "windows_notifications"; title: "Windows Notifications"; description: "Show tray notifications for important service events."; last: true }
            }

            Card {
                width: parent.width
                SectionHeading { title: "System TTS"; subtitle: "Spoken alerts of the Mobile Microphone, Screen Share, Phone Sound and Phone Webcam." }
                SwitchRow { key: "voice_alerts"; title: "System TTS alerts"; source: Backend.mobileMic.state
                            description: "Off: no spoken alerts at all, neither on the speakers nor in the microphone. Bot Live Chat keeps reading. Saved at once."
                            save: on => Backend.mobileMic.setToggle("voice_alerts", on) }
                SwitchRow { key: "system_tts_to_mic"; title: "Send System TTS into the microphone"; last: true
                            description: "Off: alerts play only on the speakers. On: they are also spoken into CABLE Input, so apps that use CABLE Output as the microphone hear them. Needs VB-CABLE. Saved at once." }
                Note { text: Ui.tr("\"Voice alerts (gTTS)\" on the Mobile Microphone page is the same switch as System TTS alerts. Bot Live Chat has its own switch on the Voice to Mic page.") }
            }

            Card {
                width: parent.width
                SectionHeading { title: "Version & Updates"; subtitle: "Check stable GitHub tags without interrupting your work." }
                RowLayout { width: parent.width
                    Text { Layout.fillWidth: true; text: Ui.tr("Current version"); color: Theme.text }
                    Text { text: "v" + Backend.version; color: Theme.text; font.bold: true } }
                RowLayout { width: parent.width
                    Text { Layout.fillWidth: true; text: Ui.tr("Latest GitHub tag"); color: Theme.text }
                    Text { text: page.s.latest_tag || Ui.tr("Not checked"); color: Theme.text; font.bold: true } }
                Note {
                    text: page.s.update_status || ""
                    style: page.s.update_status_key === "A new version is available" ? "success"
                         : page.s.update_status_key === "Unable to check for updates" ? "danger" : "muted"
                }
                SwitchRow { key: "auto_check_updates"; title: "Automatically check for updates"; last: true
                            description: "Check GitHub tags once in the background after the app starts." }
                RowLayout {
                    width: parent.width
                    AppButton { Layout.fillWidth: true; label: page.s.checking ? "CHECKING..." : "CHECK NOW"; enabled: !page.s.checking
                                onClicked: page.st.checkUpdates() }
                    AppButton { Layout.fillWidth: true; kind: "neutral"; label: "OPEN RELEASE"; enabled: !!page.s.latest_tag
                                onClicked: page.st.openRelease() }
                }
            }

            Card {
                width: parent.width
                SectionHeading { title: "About"; subtitle: "TDitbam Streamer Suite and the third-party software it uses." }
                Note {

                    text: "VB-CABLE Virtual Audio Driver — developed by VB-Audio Software, Donationware (https://vb-audio.com/Cable/). VB-CABLE is a donationware, all participations are welcome.\n"
                        + "scrcpy — Genymobile / Romain Vimont, Apache 2.0, includes Android Debug Bridge (AOSP, Apache 2.0).\n"
                        + "Qt 6 / Qt for Python (PySide6) — The Qt Company, LGPLv3 (dynamically linked, unmodified)."
                }
                RowLayout {
                    width: parent.width
                    AppButton { Layout.fillWidth: true; kind: "neutral"; label: "THIRD-PARTY NOTICES"; onClicked: Backend.openNotices() }
                    AppButton { Layout.fillWidth: true; kind: "neutral"; label: "SUPPORT VB-AUDIO"
                                onClicked: Backend.openUrl("https://shop.vb-audio.com/en/win-apps/11-vb-cable.html") }
                }
            }

            Rectangle {
                width: parent.width
                color: "#172338"
                radius: 12
                border.color: "#24466E"
                implicitHeight: infoText.implicitHeight + 24
                Text {
                    id: infoText
                    x: 14; y: 12
                    width: parent.width - 28
                    text: Ui.tr("Task Scheduler runs Streamer Suite with administrator privileges. Windows may require confirmation when this setting is changed.")
                    color: "#9CC8FF"
                    font.pixelSize: Theme.smallSize
                    wrapMode: Text.WordWrap
                }
            }

            AppButton { width: parent.width; implicitHeight: 44; kind: "success"; label: "SAVE SETTINGS"; onClicked: page.st.save() }
        }
    }
}
