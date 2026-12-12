import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import StreamerSuite
import "../components"

Item {
    id: page
    readonly property var dash: Backend.dashboard
    readonly property var s: dash.state

    function pct(value) { return value < 0 ? "N/A" : Math.round(value) + "%" }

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
}
