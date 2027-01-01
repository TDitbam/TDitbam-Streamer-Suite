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
        AppTabBar {
            id: tabs
            pageName: "settings"
            Layout.alignment: Qt.AlignHCenter
            Layout.topMargin: 2
            Layout.bottomMargin: 10
            tabs: ["General", "System TTS", "Updates", "About"]
        }
        StackLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            currentIndex: tabs.currentIndex

            ScrollPage {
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
            }

            ScrollPage {
                Card {
                    width: parent.width
                    SectionHeading { title: "System TTS"; subtitle: "Spoken alerts of the phone, Bot Live Chat, Optimizer, cleanup, shutdown timer and the program itself." }
                    SystemTtsSwitches { width: Math.min(parent.width, 560) }
                    Note { text: Ui.tr("Each system has its own switches, saved at once. Alert voice: spoken on the speakers. Into the mic: also spoken into CABLE Input, so apps that use CABLE Output as the microphone hear it. Needs VB-CABLE. Reading chat messages and Reminders have switches of their own.") }
                }
            }

            ScrollPage {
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
            }

            ScrollPage {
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
            }
        }

        // The other tabs save every change by themselves.
        AppButton {
            visible: tabs.currentIndex === 0 || tabs.currentIndex === 2
            Layout.fillWidth: true
            Layout.leftMargin: Theme.pagePad
            Layout.rightMargin: Theme.pagePad
            Layout.topMargin: 8
            Layout.bottomMargin: 12
            implicitHeight: 44
            kind: "success"
            label: "SAVE SETTINGS"
            onClicked: page.st.save()
        }
    }
}
