import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import StreamerSuite
import "../components"

Item {
    id: page
    readonly property var opt: Backend.optimizer
    readonly property var s: opt.state
    readonly property var wt: Backend.windowsTools
    readonly property var w: wt.state

    ColumnLayout {
        anchors.fill: parent
        spacing: 0
        PageHeader { Layout.fillWidth: true; title: "Windows System Tools"; subtitle: "Manage scheduled actions and Windows applications in one place." }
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
                AppTabBar { id: tabs; Layout.alignment: Qt.AlignHCenter; tabs: ["Scheduler", "WinGet Manager"] }
                StackLayout {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    currentIndex: tabs.currentIndex

                    // ------------------------------------------- scheduler
                    ColumnLayout {
                        Card {
                            Layout.fillWidth: true
                            Layout.margins: 10
                            RowLayout {
                                width: parent.width
                                SectionHeading { Layout.fillWidth: true; title: "Auto Shutdown Scheduler"; subtitle: "Shut down this PC automatically at the same time every day." }
                                AppSwitch { label: "Enable Daily Auto Shutdown"; checked: !!page.s.auto_shutdown
                                            onToggled: page.opt.setAndSave("auto_shutdown", checked) }
                            }
                            Rectangle {
                                width: parent.width
                                color: Theme.surfaceAlt
                                radius: Theme.radiusSmall
                                implicitHeight: 56
                                RowLayout {
                                    anchors.fill: parent
                                    anchors.leftMargin: 14
                                    anchors.rightMargin: 14
                                    Text { text: Ui.tr("Shutdown time"); color: Theme.text; font.bold: true; font.pixelSize: Theme.boldSize }
                                    Text { Layout.fillWidth: true; text: Ui.tr("24-hour format (HH:mm)"); color: Theme.muted; font.pixelSize: Theme.smallSize }
                                    AppButton { kind: "success"; label: "Save & Apply"; onClicked: page.opt.save() }
                                    AppTextField { implicitWidth: 100; text: page.s.shutdown_time || ""; inputMask: ""
                                                   onTextEdited: page.opt.set("shutdown_time", text) }
                                }
                            }
                        }
                        Note { Layout.leftMargin: 14; Layout.fillWidth: true
                               text: Ui.tr("Uses Windows Task Scheduler. Disable the switch to remove the daily task.") }
                        Item { Layout.fillHeight: true }
                    }

                    // ---------------------------------------------- winget
                    ColumnLayout {
                        spacing: 10
                        RowLayout {
                            Layout.fillWidth: true
                            Layout.margins: 10
                            Layout.bottomMargin: 0
                            SectionHeading { Layout.fillWidth: true; title: "WinGet App Manager"; subtitle: "Search, install, and update Windows apps from one place." }
                            Badge { text: page.w.status || ""; style: page.w.status_style || "ready" }
                        }
                        Card {
                            Layout.fillWidth: true
                            Layout.leftMargin: 10
                            Layout.rightMargin: 10
                            GridLayout {
                                width: parent.width
                                columns: 2
                                columnSpacing: 16
                                ColumnLayout {
                                    Layout.fillWidth: true
                                    Layout.preferredWidth: 2
                                    Text { text: Ui.tr("Search Packages"); color: Theme.text; font.bold: true }
                                    RowLayout {
                                        AppTextField { id: searchBox; Layout.fillWidth: true; implicitHeight: 40; hint: "e.g. vscode, discord, chrome"
                                                       onAccepted: page.wt.search(text) }
                                        AppButton { implicitHeight: 40; label: "Search"; enabled: !page.w.running; onClicked: page.wt.search(searchBox.text) }
                                    }
                                }
                                ColumnLayout {
                                    Layout.fillWidth: true
                                    Layout.preferredWidth: 1
                                    Text { text: Ui.tr("Installed Apps"); color: Theme.text; font.bold: true }
                                    AppButton { Layout.fillWidth: true; implicitHeight: 40; kind: "cyan"; label: "Upgrade All"
                                                enabled: !page.w.running; onClicked: page.wt.upgradeAll() }
                                }
                            }
                            Rectangle { width: parent.width; height: 1; color: Theme.border }
                            RowLayout {
                                width: parent.width
                                Text { Layout.preferredWidth: 145; text: Ui.tr("Install by Package ID"); color: Theme.text; font.bold: true }
                                AppTextField { id: installBox; Layout.fillWidth: true; hint: "e.g. Microsoft.VisualStudioCode"
                                               onAccepted: page.wt.install(text) }
                                AppButton { kind: "success"; label: "Install"; enabled: !page.w.running; onClicked: page.wt.install(installBox.text) }
                            }
                        }
                        Card {
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            Layout.leftMargin: 10
                            Layout.rightMargin: 10
                            Layout.bottomMargin: 10
                            padding: 10
                            RowLayout {
                                width: parent.width
                                Text { Layout.fillWidth: true; text: Ui.tr("Results"); color: Theme.text; font.bold: true }
                                AppButton { kind: "ghost"; implicitHeight: 28; label: "Clear"; onClicked: page.wt.clear() }
                            }
                            LogView {
                                width: parent.width
                                height: Math.max(120, parent.parent.height - 70)
                                model: page.wt.logModel
                                onClearRequested: page.wt.clear()
                            }
                        }
                    }
                }
            }
        }
    }
}
